from dataclasses import dataclass


@dataclass(frozen=True)
class IncomingMessage:
    """Mensaje normalizado: lo único que el agente conoce de un canal."""

    channel: str
    user_id: str
    text: str

    @property
    def session_key(self) -> str:
        return f"{self.channel}:{self.user_id}"

