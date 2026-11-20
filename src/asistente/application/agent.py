import logging
import time
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from functools import reduce

from asistente.application.formato import a_texto_plano, enmascarar_datos_personales
from asistente.application.guardrails import LimitadorFrecuencia, Limits, trim_history
from asistente.application.heuristicas import es_trivial, tipo_trivial
from asistente.application.llm import Message
from asistente.application.locks import KeyedLock
from asistente.application.messages import IncomingMessage
from asistente.application.ports import Sesion, SessionStore
from asistente.application.proceso_informacion import TEXTO_CANCELADO, ProcesoInformacionFlow
from asistente.application.respuesta import Respuesta
from asistente.application.respuestas import vistas
from asistente.application.respuestas.base import Catalogo, Contexto, Salida
from asistente.application.seleccion import resolver_opcion
from asistente.application.selector import Selector
from asistente.domain.conversacion import ProgramaConsultado, transicion
from asistente.domain.programas import Foco

log = logging.getLogger(__name__)

FALLBACK_REPLY = (
    "No pudimos completar su consulta en este momento. Intente nuevamente en unos minutos "
    "o escriba a Inscripciones."
)

# Lo que queda en el historial en lugar de datos personales.
_USUARIO_REDACTADO = "(datos para el pedido de información)"
_RESPUESTA_REDACTADA = "(respuesta del pedido de información)"

_FRASES_CANCELAR = frozenset(
    {
        "cancelar",
        "cancelo",
        "cancelar no quiero recibir mas informacion",
        "no quiero recibir mas informacion",
    }
)

_FRASES_CONFIRMAR_EXPIRADO = frozenset(
    {
        "si",
        "si enviar",
        "si confirmo",
        "si confirmo el envio",
        "confirmo",
        "confirmar",
        "enviar",
        "dale",
        "ok",
        "listo",
        "corregir",
        "corregir un dato",
        "quiero corregir un dato",
    }
)


def _normalizar_frase(texto: str) -> str:
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn"
    )
    limpio = "".join(c if c.isalnum() or c.isspace() else " " for c in sin_tildes)
    return " ".join(limpio.split())


def _consulta_general_proximos(texto: str) -> bool:
    palabras = set(_normalizar_frase(texto).split())
    permitidas = {"que", "cuales", "propuestas", "programas", "ofertas", "cursos", "posgrados",
                  "seminarios", "y", "se", "hay", "pronto", "abre", "abren", "habre", "habren",
                  "empieza", "empiezan"}
    return ("pronto" in palabras and bool(palabras.intersection(
        {"abre", "abren", "habre", "habren", "empieza", "empiezan"})) and not (palabras - permitidas))


class Agent:
    """Mensaje → respuesta del catálogo → texto y opciones.

    La IA solo decide QUÉ respuesta corresponde y con qué parámetros (`Selector`; dentro del
    proceso de pedir más información, `ProcesoInformacionFlow.continuar`). Lo que se responde lo arma el
    código. No conoce canales, WordPress ni al proveedor de IA.
    """

    def __init__(
        self,
        store: SessionStore,
        catalogo: Catalogo,
        selector: Selector,
        informacion: ProcesoInformacionFlow,
        limits: Limits,
        locks: KeyedLock | None = None,
        hoy: Callable[[], date] = date.today,
        reloj: Callable[[], float] = time.monotonic,
        limitador: LimitadorFrecuencia | None = None,
    ) -> None:
        self._store = store
        self._catalogo = catalogo
        self._selector = selector
        self._informacion = informacion
        self._limits = limits
        self._locks = locks or KeyedLock()
        self._hoy = hoy
        self._limitador = limitador or LimitadorFrecuencia(limits, reloj=reloj)

    async def reply(self, message: IncomingMessage) -> str:
        """Solo el texto de la respuesta (lo que necesita un canal sin botones)."""
        return (await self.responder(message)).texto

    async def responder(self, message: IncomingMessage) -> Respuesta:
        """Texto y opciones elegibles; el canal decide cómo dibujarlas."""
        if (
            self._limits.max_en_espera_por_sesion > 0
            and self._locks.en_espera(message.session_key) >= self._limits.max_en_espera_por_sesion
        ):
            return Respuesta(vistas.TEXTO_LIMITE_FRECUENCIA)

        async with self._locks.acquire(message.session_key):
            sesion = await self._store.load(message.session_key)
            text = message.text.strip()[: self._limits.max_user_text_chars]
            elegida = resolver_opcion(text, sesion.opciones)  # «2», «la segunda»
            texto_efectivo = elegida.texto_al_elegir if elegida is not None else text
            pedido_activo = sesion.estado.informacion is not None

            # Una cancelación explícita de un pedido abierto se resuelve sin gastar cuota ni IA.
            if pedido_activo and _normalizar_frase(texto_efectivo) in _FRASES_CANCELAR:
                salida = Salida(TEXTO_CANCELADO, redactar=True, actualiza_proceso=True)
                respuesta = self._cerrar(sesion, texto_efectivo, salida)
                sesion.history = trim_history(sesion.history, self._limits.history_max_messages)
                await self._store.save(message.session_key, sesion)
                return respuesta

            if not self._limitador.admitir_mensaje(
                message.session_key, pedido_activo=pedido_activo
            ):
                log.info("Límite de frecuencia alcanzado para sesión")
                return Respuesta(vistas.texto_limite_frecuencia(pedido_activo), sesion.opciones)

            try:
                respuesta = await self._turno(sesion, message, texto_efectivo)
            except Exception:
                log.exception("Falló el proveedor de IA")
                respuesta = Respuesta(FALLBACK_REPLY)
                sesion.opciones = ()
            sesion.history = trim_history(sesion.history, self._limits.history_max_messages)
            await self._store.save(message.session_key, sesion)
            return respuesta

    async def abrir(self, message: IncomingMessage, nombre: str, args: dict) -> Respuesta:
        """Abre la conversación con una respuesta del catálogo elegida por el código, sin IA.

        `message.text` es lo que queda en el historial como origen. Así lo que la persona conteste
        («2», «y los requisitos») se entiende con el contexto de lo que se le mostró.
        """

        async def salida(ctx: Contexto) -> Salida:
            return await self._catalogo.ejecutar(nombre, args, ctx)

        return await self._abrir(message, salida)

    async def registrar_apertura(
        self, message: IncomingMessage, respuesta: Respuesta | None = None, *, foco: Foco | None = None
    ) -> None:
        """Registra el origen del turno y, si corresponde, la respuesta fija y el programa en foco."""
        if respuesta is None:
            async with self._locks.acquire(message.session_key):
                sesion = await self._store.load(message.session_key)
                sesion.history.append(Message(
                    role="user", text=enmascarar_datos_personales(
                        message.text[: self._limits.max_user_text_chars]
                    ),
                ))
                sesion.history = trim_history(sesion.history, self._limits.history_max_messages)
                if foco is not None:
                    sesion.estado = transicion(sesion.estado, ProgramaConsultado(foco))
                    sesion.opciones = ()
                await self._store.save(message.session_key, sesion)
            return

        async def salida(ctx: Contexto) -> Salida:
            eventos = (ProgramaConsultado(foco),) if foco is not None else ()
            return Salida(respuesta.texto, respuesta.opciones, eventos)

        await self._abrir(message, salida)

    async def _abrir(self, message: IncomingMessage, producir) -> Respuesta:
        async with self._locks.acquire(message.session_key):
            sesion = await self._store.load(message.session_key)
            ctx = Contexto(
                estado=sesion.estado,
                conversacion_id=message.conversation_id,
                usuario=message.user_id,
                hoy=self._hoy(),
                primer_contacto=not any(m.role == "assistant" for m in sesion.history),
            )
            respuesta = self._cerrar(sesion, message.text, await producir(ctx))
            sesion.history = trim_history(sesion.history, self._limits.history_max_messages)
            await self._store.save(message.session_key, sesion)
            return respuesta

    async def _turno(self, sesion: Sesion, message: IncomingMessage, text: str) -> Respuesta:
        pedido_expirado = sesion.estado.pedido_expirado
        if pedido_expirado:
            sesion.estado = replace(sesion.estado, pedido_expirado=False)
            if (
                sesion.estado.informacion is None
                and _normalizar_frase(text) in _FRASES_CONFIRMAR_EXPIRADO
            ):
                return self._cerrar(
                    sesion, text, Salida(vistas.TEXTO_PEDIDO_EXPIRADO, vistas.MENU_INICIAL)
                )

        ctx = Contexto(
            estado=sesion.estado,
            conversacion_id=message.conversation_id,
            usuario=message.user_id,
            hoy=self._hoy(),
            primer_contacto=not any(m.role == "assistant" for m in sesion.history),
        )

        if sesion.estado.informacion is not None:
            if not self._limitador.admitir_llamada_ia():
                return Respuesta(vistas.texto_limite_frecuencia(True), sesion.opciones)
            salida = await self._informacion.continuar(ctx, text)
            if salida is not None:
                return self._cerrar(sesion, text, salida)
            # Era otra consulta: se atiende normalmente y el proceso sigue abierto.

        if _consulta_general_proximos(text):
            nombre, args = "proximas_convocatorias", {}
        elif es_trivial(text):  # saludo, gracias, chau: no hace falta la IA
            nombre, args = "saludo", {"tipo": tipo_trivial(text)}
        else:
            if not self._limitador.admitir_llamada_ia():
                return Respuesta(
                    vistas.texto_limite_frecuencia(sesion.estado.informacion is not None),
                    sesion.opciones,
                )
            historial = [*sesion.history, Message(role="user", text=text)]
            elegida = await self._selector.elegir(historial, sesion.estado, ctx.hoy)
            nombre, args = elegida or ("no_entendi", {})
            if pedido_expirado and nombre == "no_entendi":
                return self._cerrar(
                    sesion, text, Salida(vistas.TEXTO_PEDIDO_EXPIRADO, vistas.MENU_INICIAL)
                )
        log.info("Respuesta elegida: %s", nombre)

        salida = await self._catalogo.ejecutar(nombre, args, ctx)
        return self._cerrar(sesion, text, salida)

    @staticmethod
    def _cerrar(sesion: Sesion, text: str, salida: Salida) -> Respuesta:
        """Guarda el turno (sin datos personales si la salida los lleva) y arma la respuesta."""
        texto = a_texto_plano(salida.texto)
        sesion.history.append(
            Message(
                role="user",
                text=_USUARIO_REDACTADO if salida.redactar else enmascarar_datos_personales(text),
            )
        )
        sesion.history.append(
            Message(role="assistant", text=_RESPUESTA_REDACTADA if salida.redactar else texto)
        )
        estado = reduce(transicion, salida.eventos, sesion.estado)
        if salida.actualiza_proceso:
            estado = replace(estado, informacion=salida.proceso)
        sesion.estado = estado
        sesion.opciones = salida.opciones
        return Respuesta(texto, salida.opciones)
