"""El selector: la única llamada a la IA en un turno normal.

Le muestra al modelo el catálogo de respuestas como funciones y lo obliga a llamar a una,
completando sus parámetros con lo que dijo la persona. No redacta nada: lo que se responde lo
arma el código (ver `application/respuestas/`).
"""

from datetime import date

from asistente.application.llm import Message
from asistente.application.ports import LLMClient
from asistente.application.prompts import SELECTOR_PROMPT
from asistente.application.respuestas.base import Catalogo
from asistente.domain.conversacion import EstadoConversacion


def _solo_texto(history: list[Message], ultimos: int = 6) -> list[Message]:
    """Los últimos turnos de texto: alcanza para entender «la segunda» o «y los requisitos»."""
    turnos = [Message(role=m.role, text=m.text) for m in history if m.text and m.role != "tool"]
    turnos = turnos[-ultimos:]
    while turnos and turnos[0].role != "user":
        turnos = turnos[1:]
    return turnos


def _contexto(estado: EstadoConversacion, hoy: date) -> str:
    lineas = [f"Hoy es {hoy.isoformat()}."]
    if estado.foco:
        lineas.append(
            f"Programa en foco: «{estado.foco.nombre}» ({estado.foco.categoria.value})."
        )
    return "\n".join(lineas)


class Selector:
    def __init__(self, llm: LLMClient, catalogo: Catalogo) -> None:
        self._llm = llm
        self._catalogo = catalogo

    async def elegir(
        self, history: list[Message], estado: EstadoConversacion, hoy: date
    ) -> tuple[str, dict] | None:
        """Respuesta elegida y sus parámetros, o None si el modelo no eligió una válida.

        Puede lanzar si el proveedor falla; el agente lo traduce a la respuesta alternativa.
        """
        turnos = _solo_texto(history)
        if not turnos or turnos[-1].role != "user":
            return None
        turnos[-1] = Message(
            role="user",
            text=f"{turnos[-1].text}\n\nContexto de la conversación:\n{_contexto(estado, hoy)}",
        )
        reply = await self._llm.generate(
            turnos,
            SELECTOR_PROMPT,
            self._catalogo.specs(),
            obligar_herramienta=True,
        )
        for call in reply.tool_calls:
            if self._catalogo.contiene(call.name):
                return call.name, dict(call.args)
        return None
