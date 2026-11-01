import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from functools import reduce

from asistente.application.formato import a_texto_plano
from asistente.application.guardrails import Limits, trim_history
from asistente.application.intenciones import MENU_INICIAL, RUTAS, ClasificadorIntencion
from asistente.application.llm import Message, ToolResult
from asistente.application.locks import KeyedLock
from asistente.application.messages import IncomingMessage
from asistente.application.ports import LLMClient, SessionStore, Sesion
from asistente.application.proceso_precios import Paso, ProcesoPreciosFlow
from asistente.application.respuesta import Opcion, Respuesta
from asistente.application.tools.registry import ToolRegistry
from asistente.domain.conversacion import EventoConversacion, describir, transicion
from asistente.domain.intenciones import Intencion

log = logging.getLogger(__name__)

FALLBACK_REPLY = (
    "No pude completar la consulta ahora. Probá de nuevo en unos minutos "
    "o escribí a Inscripciones."
)

# Lo que queda en el historial en lugar de datos personales.
_USUARIO_REDACTADO = "(datos para el envío de valores)"
_RESPUESTA_REDACTADA = "(respuesta del proceso de envío de valores)"


class Agent:
    """Mensaje → intención (IA) → ruta → herramientas permitidas → respuesta.

    Una intención de un conjunto cerrado decide qué herramientas puede usar el modelo
    en el turno. «Precios» es un proceso con estado (ver `ProcesoPreciosFlow`). No
    conoce canales, WordPress ni al proveedor de IA.
    """

    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        store: SessionStore,
        system_prompt: str,
        limits: Limits,
        clasificador: ClasificadorIntencion,
        precios: ProcesoPreciosFlow,
        locks: KeyedLock | None = None,
        hoy: Callable[[], date] = date.today,
    ) -> None:
        self._llm = llm
        self._tools = tools
        self._store = store
        self._system_prompt = system_prompt
        self._limits = limits
        self._clasificador = clasificador
        self._precios = precios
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
            sesion.history = trim_history(sesion.history, self._limits.history_max_messages)
            await self._store.save(message.session_key, sesion)
            return respuesta

    async def _turno(self, sesion: Sesion, message: IncomingMessage, text: str) -> Respuesta:
        if sesion.estado.precios is not None:
            paso = await self._precios.continuar(
                sesion.estado, text, message.channel, message.user_id
            )
            if not paso.delegar:
                return await self._aplicar_paso(sesion, text, paso)

        primer_contacto = not any(m.role == "assistant" for m in sesion.history)
        sesion.history.append(Message(role="user", text=text))
        intencion = await self._clasificador.clasificar(sesion.history, sesion.estado)
        log.info("Intención detectada: %s", intencion.value)
        if intencion is Intencion.PRECIOS:
            paso = self._precios.iniciar(sesion.estado)
            return await self._aplicar_paso(sesion, text, paso, ya_agregado=True)
        ruta = RUTAS[intencion]
        answer, _, opciones = await self._responder(sesion, ruta.herramientas, ruta.directiva)
        if intencion is Intencion.SALUDO and primer_contacto:
            opciones = MENU_INICIAL
        return Respuesta(answer, opciones)

    async def _aplicar_paso(
        self, sesion: Sesion, text: str, paso: Paso, ya_agregado: bool = False
    ) -> Respuesta:
        if not ya_agregado:
            sesion.history.append(
                Message(role="user", text=_USUARIO_REDACTADO if paso.redactar else text)
            )
        sesion.estado = replace(sesion.estado, precios=paso.proceso)
        answer, eventos, opciones = await self._responder(
            sesion,
            paso.herramientas,
            paso.directiva,
            guardar_como=_RESPUESTA_REDACTADA if paso.redactar else None,
        )
        sesion.estado = replace(
            sesion.estado, precios=self._precios.tras_herramientas(sesion.estado, eventos)
        )
        if paso.anexo and answer != FALLBACK_REPLY:
            answer = f"{answer}\n\n{paso.anexo}"
        return Respuesta(answer, paso.opciones or opciones)

    async def _responder(
        self,
        sesion: Sesion,
        herramientas: frozenset[str],
        directiva: str,
        guardar_como: str | None = None,
    ) -> tuple[str, list[EventoConversacion], tuple[Opcion, ...]]:
        """Bucle modelo → herramientas permitidas → respuesta final."""
        answer = FALLBACK_REPLY
        eventos: list[EventoConversacion] = []
        opciones: tuple[Opcion, ...] = ()
        specs = self._tools.specs(herramientas)
        for _ in range(self._limits.max_tool_rounds):
            system = (
                f"{self._system_prompt}\nHoy es {self._hoy().isoformat()}.\n"
                f"{describir(sesion.estado)}\n"
                f"Instrucción del turno: {directiva}"
            )
            try:
                reply = await self._llm.generate(sesion.history, system, specs)
            except Exception:
                log.exception("Falló el proveedor de IA")
                break
            if not reply.text and not reply.tool_calls:
                break
            texto = a_texto_plano(reply.text)  # lo guardado es lo que ve la persona
            sesion.history.append(
                Message(role="assistant", text=texto, tool_calls=reply.tool_calls)
            )

            if not reply.tool_calls:
                answer = texto or FALLBACK_REPLY
                if answer == FALLBACK_REPLY:
                    opciones = ()
                if guardar_como:
                    sesion.history[-1] = Message(role="assistant", text=guardar_como)
                break

            results = []
            directa = ""
            for call in reply.tool_calls:
                resultado = await self._tools.execute(call.name, call.args, herramientas)
                eventos.extend(resultado.eventos)
                opciones = resultado.opciones or opciones
                directa = directa or resultado.respuesta_directa
                sesion.estado = reduce(transicion, resultado.eventos, sesion.estado)
                results.append(ToolResult(call.name, resultado.datos, call.id))
            sesion.history.append(Message(role="tool", tool_results=tuple(results)))
            if directa:
                answer = directa
                sesion.history.append(Message(role="assistant", text=guardar_como or directa))
                break
        return answer, eventos, opciones
