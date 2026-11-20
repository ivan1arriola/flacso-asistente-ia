from dataclasses import dataclass

from asistente.domain.programas import Foco


@dataclass(frozen=True)
class IncomingMessage:
    """Mensaje normalizado: lo único que el agente conoce de quien escribe.

    `conversation_id` es una clave opaca: la arma el adaptador y el núcleo no la interpreta.
    """

    conversation_id: str
    user_id: str
    text: str
    foco: Foco | None = None
    origen: str = ""

    @property
    def session_key(self) -> str:
        return self.conversation_id
