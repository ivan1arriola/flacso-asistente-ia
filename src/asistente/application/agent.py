import logging
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import date
from functools import reduce

from asistente.application.formato import a_texto_plano, enmascarar_datos_personales
from asistente.application.guardrails import Admision, LimitadorFrecuencia, Limits, trim_history
from asistente.application.heuristicas import es_trivial, tipo_trivial
from asistente.application.llm import Message
from asistente.application.locks import KeyedLock
from asistente.application.messages import IncomingMessage, PREFIJO_CONFIRMACION
from asistente.application.ports import Sesion, SessionStore
from asistente.application.proceso_informacion import TEXTO_CANCELADO, ProcesoInformacionFlow
from asistente.application.redactor import Redactor
from asistente.application.respuesta import Opcion, Respuesta
from asistente.application.respuestas import vistas
from asistente.application.respuestas.base import Catalogo, Contexto, Salida, TipoRespuesta
from asistente.application.seleccion import es_referencia_opcion, resolver_opcion, resolver_opcion_por_texto
from asistente.application.selector import Selector
from asistente.domain.conversacion import (
    BusquedaRealizada, ConsultaRegistrada, EstadoConversacion, ProgramaConsultado, transicion,
)

log = logging.getLogger(__name__)
PrepararRespuesta = Callable[[Respuesta, Sesion | None], Awaitable[None]]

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

# Una vista con opciones numeradas no se redacta: «2» depende del orden del texto.
_LISTA_NUMERADA = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)

_FRASES_VOLVER_AL_RESUMEN = frozenset({"volver al resumen", "volver al resumen sin cambios"})

# Reenvío de la confirmación justo después de registrar.
_FRASES_REENVIO = frozenset(
    {"si", "si enviar", "si confirmo", "si confirmo el envio", "confirmo", "confirmar", "enviar"}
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
        correo: str = "",
        redactor: Redactor | None = None,
    ) -> None:
        self._correo = correo
        self._redactor = redactor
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

    async def responder(
        self, message: IncomingMessage, *, preparar: PrepararRespuesta | None = None,
    ) -> Respuesta:
        """Devuelve texto y opciones. Si se indica `preparar`, ese callback persiste el turno."""
        if (
            self._limits.max_en_espera_por_sesion > 0
            and self._locks.en_espera(message.session_key) >= self._limits.max_en_espera_por_sesion
        ):
            respuesta = self._aviso_limite(message.session_key, False, ())
            if preparar is not None:
                await preparar(respuesta, None)
            return respuesta

        async with self._locks.acquire(message.session_key):
            sesion = await self._store.load(message.session_key)
            text = message.text.strip()[: self._limits.max_user_text_chars]
            elegida = None
            if message.foco is None and not message.origen:
                elegida = resolver_opcion(text, sesion.opciones)
                if (
                    elegida is None and not sesion.opciones and sesion.estado.informacion is None
                    and any(m.role == "assistant" for m in sesion.history)
                ):
                    # Las opciones vencieron pero el menú inicial es fijo: «1» horas después sigue valiendo.
                    elegida = resolver_opcion(text, vistas.MENU_INICIAL)
            if elegida is not None and not elegida.plantilla:
                # Los menús persistidos por versiones anteriores pueden no tener plantilla.
                elegida = resolver_opcion_por_texto(elegida.texto_al_elegir, vistas.MENU_INICIAL) or elegida
            texto_efectivo = elegida.texto_al_elegir if elegida is not None else text
            pedido_activo = sesion.estado.informacion is not None

            # Una cancelación explícita de un pedido abierto se resuelve sin gastar cuota ni IA.
            frase = _normalizar_frase(texto_efectivo)
            pedido = sesion.estado.informacion
            # Durante una corrección, «Cancelar» a secas abandona la corrección, no el pedido.
            volver = (
                pedido is not None and pedido.en_correccion
                and (frase in _FRASES_VOLVER_AL_RESUMEN or frase in {"cancelar", "cancelo"})
            )
            if volver:
                respuesta = self._cerrar(sesion, texto_efectivo, self._informacion.volver_al_resumen(pedido))
            elif pedido_activo and frase in _FRASES_CANCELAR:
                salida = Salida(TEXTO_CANCELADO, redactar=True, actualiza_proceso=True)
                respuesta = self._cerrar(sesion, texto_efectivo, salida)
            elif (admision := self._limitador.admitir_mensaje(
                message.session_key, pedido_activo=pedido_activo
            )) is not Admision.ADMITIDO:
                log.info("Límite de frecuencia alcanzado para sesión")
                respuesta = self._aviso_limite(
                    message.session_key, pedido_activo, sesion.opciones, admision,
                )
                if preparar is not None:
                    await preparar(respuesta, None)
                return respuesta
            else:
                try:
                    respuesta = await self._turno(sesion, message, texto_efectivo, elegida)
                except Exception:
                    log.exception("Falló el proveedor de IA")
                    respuesta = Respuesta(vistas.texto_fallo_proveedor(self._correo), vistas.MENU_INICIAL)
                    sesion.opciones = vistas.MENU_INICIAL
                    sesion.estado = self._invalidar_resumen(sesion.estado)
            await self._guardar_turno(message, sesion, respuesta, preparar)
            return respuesta

    def _aviso_limite(
        self, session_key: str, pedido_activo: bool, opciones, admision: Admision | None = None,
    ) -> Respuesta:
        """El aviso de límite sale una vez por ráfaga; después, texto vacío: el adaptador no envía nada.

        Si no, un bot del otro lado que contesta cada aviso arma un bucle.
        """
        admision = admision or self._limitador.rechazar(session_key)
        if admision is Admision.RECHAZO_REPETIDO:
            return Respuesta("")
        return Respuesta(vistas.texto_limite_frecuencia(pedido_activo), opciones)

    async def abrir(
        self, message: IncomingMessage, nombre: str, args: dict, *, preparar: PrepararRespuesta | None = None,
    ) -> Respuesta:
        """Abre la conversación con una respuesta del catálogo elegida por el código, sin IA.

        `message.text` es lo que queda en el historial como origen. Así lo que la persona conteste
        («2», «y los requisitos») se entiende con el contexto de lo que se le mostró.
        """

        async def salida(ctx: Contexto) -> Salida:
            return await self._catalogo.ejecutar(nombre, args, ctx)

        return await self._abrir(message, salida, preparar)

    async def adjunto_sin_texto(
        self, message: IncomingMessage, *, preparar: PrepararRespuesta | None = None,
    ) -> Respuesta | None:
        """Aviso fijo con el menú, sin IA; None si ya se le avisó en esta conversación.

        shortcut: «ya se avisó» se lee del historial guardado (sin marca de tiempo); vuelve a avisar
        cuando el historial lo recorta o la sesión vence.
        """
        async with self._locks.acquire(message.session_key):
            sesion = await self._store.load(message.session_key)
            if any(m.role == "assistant" and m.text == vistas.TEXTO_ADJUNTO_SIN_TEXTO for m in sesion.history):
                return None
            respuesta = self._cerrar(
                sesion, vistas.TEXTO_ADJUNTO_ORIGEN,
                Salida(vistas.TEXTO_ADJUNTO_SIN_TEXTO, vistas.MENU_INICIAL),
            )
            await self._guardar_turno(message, sesion, respuesta, preparar)
            return respuesta

    async def registrar_apertura(
        self, message: IncomingMessage, respuesta: Respuesta, *, preparar: PrepararRespuesta | None = None,
    ) -> None:
        """Registra un turno completo con una respuesta fija."""
        async def salida(ctx: Contexto) -> Salida:
            return Salida(respuesta.texto, respuesta.opciones)

        await self._abrir(message, salida, preparar)

    async def _guardar_turno(
        self, message: IncomingMessage, sesion: Sesion, respuesta: Respuesta,
        preparar: PrepararRespuesta | None,
    ) -> None:
        sesion.history = trim_history(sesion.history, self._limits.history_max_messages)
        if preparar is None:
            await self._store.save(message.session_key, sesion)
        else:
            # El adaptador guarda el turno junto con la respuesta que va a entregar.
            await preparar(respuesta, sesion)

    async def _abrir(self, message: IncomingMessage, producir, preparar: PrepararRespuesta | None) -> Respuesta:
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
            await self._guardar_turno(message, sesion, respuesta, preparar)
            return respuesta

    async def _turno(
        self, sesion: Sesion, message: IncomingMessage, text: str, opcion: Opcion | None,
    ) -> Respuesta:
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

        recibo = sesion.estado.registro_reciente
        if recibo:
            simulada = sesion.estado.registro_simulado
            sesion.estado = replace(sesion.estado, registro_reciente="", registro_simulado=False)
            if sesion.estado.informacion is None and (
                message.text.strip() == f"{PREFIJO_CONFIRMACION}{recibo}"
                or _normalizar_frase(text) in _FRASES_REENVIO
            ):
                # Se vuelve a dejar el recibo para cubrir también un tercer toque.
                texto_recibo = vistas.TEXTO_YA_SIMULADA if simulada else vistas.TEXTO_YA_REGISTRADA
                return self._cerrar(
                    sesion, text,
                    Salida(texto_recibo, vistas.MENU_INICIAL, eventos=(ConsultaRegistrada(recibo, simulada),)),
                )

        estado = sesion.estado
        con_referencia = message.foco is not None or bool(message.origen)
        referencia_sin_resolver = message.foco is None and bool(message.origen)
        if message.foco is not None:
            estado = transicion(estado, ProgramaConsultado(message.foco))
        elif referencia_sin_resolver:
            estado = replace(estado, foco=None)
        ctx = Contexto(
            estado=estado,
            conversacion_id=message.conversation_id,
            usuario=message.user_id,
            hoy=self._hoy(),
            primer_contacto=not any(m.role == "assistant" for m in sesion.history),
            texto_usuario=text,
        )

        directa = (
            (opcion.plantilla, opcion.parametros)
            if opcion is not None and self._catalogo.contiene(opcion.plantilla)
            else None
        )
        if (
            estado.informacion is None and not con_referencia
            and not sesion.opciones and es_referencia_opcion(text)
        ):
            return self._cerrar(sesion, text, Salida(vistas.TEXTO_VOLVER_AL_MENU, vistas.MENU_INICIAL))
        programa_pedido = estado.informacion.programa if estado.informacion is not None else None
        foco_distinto = (
            message.foco is not None
            and (
                programa_pedido is None
                or (message.foco.categoria, message.foco.id) != (programa_pedido.categoria, programa_pedido.id)
            )
        )
        if directa is None and estado.informacion is not None and not foco_distinto:
            original = message.text.strip()
            opcion_vigente = opcion if len(original) <= self._limits.max_user_text_chars else None
            salida = await self._informacion.confirmar(ctx, original, opcion_vigente)
            if salida is None:
                if not self._limitador.admitir_llamada_ia():
                    return self._aviso_limite(message.session_key, True, sesion.opciones)
                texto_datos = (
                    original[: self._limits.max_user_text_chars]
                    if opcion is not None and opcion.valor.startswith(PREFIJO_CONFIRMACION)
                    else text
                )
                salida = await self._informacion.continuar(ctx, texto_datos)
            if salida is not None:
                return self._cerrar(sesion, text, salida)
            # Era otra consulta: se atiende normalmente y el proceso sigue abierto.

        consulto_ia = False
        if directa is not None:
            nombre, args = directa
        elif _consulta_general_proximos(text):
            nombre, args = "proximas_convocatorias", {}
        elif es_trivial(text):  # saludo, gracias, chau: no hace falta la IA
            nombre, args = "saludo", {"tipo": tipo_trivial(text)}
        else:
            if not self._limitador.admitir_llamada_ia():
                return self._aviso_limite(
                    message.session_key, sesion.estado.informacion is not None, sesion.opciones,
                )
            historial = [] if referencia_sin_resolver else list(sesion.history)
            if message.origen:
                historial.append(Message(role="user", text=message.origen))
            historial.append(Message(role="user", text=text))
            elegida = await self._selector.elegir(historial, ctx.estado, ctx.hoy)
            nombre, args = elegida or ("no_entendi", {})
            consulto_ia = elegida is not None
            if nombre == "no_entendi" and referencia_sin_resolver and not pedido_expirado:
                # Vino de un anuncio o publicación sin programa identificado (p. ej. «¿Costos?»): no es un error
                # de la persona, así que se le pregunta qué quiere consultar en lugar de «No pudimos entender».
                sesion.estado = ctx.estado
                return self._cerrar(
                    sesion, text, Salida(vistas.TEXTO_REFERENCIA_ACLARAR, vistas.MENU_INICIAL)
                )
            if pedido_expirado and nombre == "no_entendi":
                return self._cerrar(
                    sesion, text, Salida(vistas.TEXTO_PEDIDO_EXPIRADO, vistas.MENU_INICIAL)
                )
        log.info("Respuesta elegida: %s", nombre)

        salida = await self._catalogo.ejecutar(nombre, args, ctx)
        if consulto_ia and self._catalogo.tipo_respuesta(nombre) is TipoRespuesta.INFORMATIVA:
            salida = await self._redactar(text, salida, ctx.hoy, nombre)
        sesion.estado = ctx.estado
        return self._cerrar(sesion, text, salida)

    async def _redactar(self, pregunta: str, salida: Salida, hoy: date, fuente: str) -> Salida:
        """La IA redacta la vista como respuesta a la pregunta; si no se puede, queda la vista."""
        if (
            self._redactor is None or salida.redactar or salida.actualiza_proceso
            or _LISTA_NUMERADA.search(salida.texto)
            # Una consulta informativa que terminó en una lista para elegir es una selección.
            or any(isinstance(e, BusquedaRealizada) for e in salida.eventos)
            or not self._limitador.admitir_llamada_ia()
        ):
            return salida
        botones = tuple(o.titulo for o in salida.opciones)
        texto = await self._redactor.redactar(pregunta, salida.texto, hoy, fuente, botones)
        if texto is None:
            return salida
        return replace(salida, texto=texto)

    @staticmethod
    def _invalidar_resumen(estado: EstadoConversacion) -> EstadoConversacion:
        pedido = estado.informacion
        if pedido is not None and pedido.id_resumen:
            return replace(estado, informacion=replace(pedido, id_resumen=""))
        return estado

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
        historial = texto
        if salida.redactar:
            historial = _RESPUESTA_REDACTADA
        elif len(texto) > 160 and salida.resumen_historial:
            historial = enmascarar_datos_personales(salida.resumen_historial)
        sesion.history.append(Message(role="assistant", text=historial))
        estado = reduce(transicion, salida.eventos, sesion.estado)
        if salida.actualiza_proceso:
            estado = replace(estado, informacion=salida.proceso)
        sesion.estado = estado if salida.actualiza_proceso else Agent._invalidar_resumen(estado)
        sesion.opciones = salida.opciones
        return Respuesta(texto, salida.opciones)
