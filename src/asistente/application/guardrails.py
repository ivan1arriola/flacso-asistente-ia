from dataclasses import dataclass

from asistente.application.llm import Message


@dataclass(frozen=True)
class Limits:
    max_tool_rounds: int = 5
    history_max_messages: int = 30
    max_user_text_chars: int = 2000


def trim_history(history: list[Message], max_messages: int) -> list[Message]:
    """Recorta por el principio sin dejar un resultado de herramienta huérfano:
    los proveedores rechazan un historial que no empieza con un turno del usuario."""
    if len(history) <= max_messages:
        return history
    trimmed = history[-max_messages:]
    while trimmed and trimmed[0].role != "user":
        trimmed = trimmed[1:]
    return trimmed
