import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from functools import reduce

from asistente.application.formato import a_texto_plano, enmascarar_datos_personales
from asistente.application.guardrails import Limits, trim_history
from asistente.application.heuristicas import es_trivial, tipo_trivial
from asistente.application.llm import Message
from asistente.application.locks import KeyedLock
from asistente.application.messages import IncomingMessage
from asistente.application.ports import SessionStore, Sesion
from asistente.application.proceso_informacion import ProcesoInformacionFlow
from asistente.application.respuesta import Respuesta
from asistente.application.respuestas.base import Catalogo, Contexto, Salida
from asistente.application.selector import Selector
from asistente.application.seleccion import resolver_opcion
from asistente.domain.conversacion import transicion

log = logging.getLogger(__name__)

FALLBACK_REPLY = (
    "No pudimos completar su consulta en este momento. Intente nuevamente en unos minutos "
    "o escriba a Inscripciones."
)

# Lo que queda en el historial en lugar de datos personales.
_USUARIO_REDACTADO = "(datos para el pedido de información)"
_RESPUESTA_REDACTADA = "(respuesta del pedido de información)"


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
    ) -> None:
        self._store = store
        self._catalogo = catalogo
        self._selector = selector
        self._informacion = informacion
        self._limits = limits
        self._locks = locks or KeyedLock()
        self._hoy = hoy

    async def reply(self, message: IncomingMessage) -> str:
        """Solo el texto de la respuesta (lo que necesita un canal sin botones)."""
        return (await self.responder(message)).texto

    async def responder(self, message: IncomingMessage) -> Respuesta:
        """Texto y opciones elegibles; el canal decide cómo dibujarlas."""
        async with self._locks.acquire(message.session_key):
            sesion = await self._store.load(message.session_key)
            text = message.text.strip()[: self._limits.max_user_text_chars]
            try:
                respuesta = await self._turno(sesion, message, text)
            except Exception:
                log.exception("Falló el proveedor de IA")
                respuesta = Respuesta(FALLBACK_REPLY)
                sesion.opciones = ()
            sesion.history = trim_history(sesion.history, self._limits.history_max_messages)
            await self._store.save(message.session_key, sesion)
            return respuesta

    async def _turno(self, sesion: Sesion, message: IncomingMessage, text: str) -> Respuesta:
        elegida = resolver_opcion(text, sesion.opciones)  # «2», «la segunda»
        if elegida is not None:
            text = elegida.texto_al_elegir  # lo mismo que si hubiera tocado la opción
        ctx = Contexto(
            estado=sesion.estado,
            canal=message.channel,
            usuario=message.user_id,
            hoy=self._hoy(),
            primer_contacto=not any(m.role == "assistant" for m in sesion.history),
        )

        if sesion.estado.informacion is not None:
            salida = await self._informacion.continuar(ctx, text)
            if salida is not None:
                return self._cerrar(sesion, text, salida)
            # Era otra consulta: se atiende normalmente y el proceso sigue abierto.

        if es_trivial(text):  # saludo, gracias, chau: no hace falta la IA
            nombre, args = "saludo", {"tipo": tipo_trivial(text)}
        else:
            historial = [*sesion.history, Message(role="user", text=text)]
            elegida = await self._selector.elegir(historial, sesion.estado, ctx.hoy)
            nombre, args = elegida or ("no_entendi", {})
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
