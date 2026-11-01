import logging
from functools import reduce

from asistente.application.guardrails import Limits, trim_history
from asistente.application.llm import Message, ToolResult
from asistente.application.locks import KeyedLock
from asistente.application.messages import IncomingMessage
from asistente.application.ports import LLMClient, SessionStore
from asistente.application.tools.registry import ToolRegistry
from asistente.domain.conversacion import describir, transicion

log = logging.getLogger(__name__)

FALLBACK_REPLY = (
    "No pude completar la consulta ahora. Probá de nuevo en unos minutos "
    "o escribí a Inscripciones."
)


class Agent:
    """Bucle mensaje → modelo → herramientas → respuesta.

    No conoce canales, WordPress ni al proveedor de IA. Mantiene el historial y
    el estado de la conversación por sesión, y le informa el estado al modelo
    en cada turno.
    """

    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        store: SessionStore,
        system_prompt: str,
        limits: Limits,
        locks: KeyedLock | None = None,
    ) -> None:
        self._llm = llm
        self._tools = tools
        self._store = store
        self._system_prompt = system_prompt
        self._limits = limits
        self._locks = locks or KeyedLock()

    async def reply(self, message: IncomingMessage) -> str:
        async with self._locks.acquire(message.session_key):
            sesion = await self._store.load(message.session_key)
            text = message.text.strip()[: self._limits.max_user_text_chars]
            sesion.history.append(Message(role="user", text=text))

            answer = FALLBACK_REPLY
            for _ in range(self._limits.max_tool_rounds):
                system = f"{self._system_prompt}\n{describir(sesion.estado)}"
                try:
                    reply = await self._llm.generate(sesion.history, system, self._tools.specs())
                except Exception:
                    log.exception("Falló el proveedor de IA")
                    break
                if not reply.text and not reply.tool_calls:
                    break
                sesion.history.append(
                    Message(role="assistant", text=reply.text, tool_calls=reply.tool_calls)
                )

                if not reply.tool_calls:
                    answer = reply.text.strip() or FALLBACK_REPLY
                    break

                results = []
                for call in reply.tool_calls:
                    resultado = await self._tools.execute(call.name, call.args)
                    sesion.estado = reduce(transicion, resultado.eventos, sesion.estado)
                    results.append(ToolResult(call.name, resultado.datos, call.id))
                sesion.history.append(Message(role="tool", tool_results=tuple(results)))

            sesion.history = trim_history(sesion.history, self._limits.history_max_messages)
            await self._store.save(message.session_key, sesion)
            return answer
