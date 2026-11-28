from dataclasses import dataclass

from asistente.domain.programas import Foco


PREFIJO_CONFIRMACION = "confirmar-consulta:"
VALOR_LEGADO_CONFIRMACION = "Sí, confirmo el envío"


@dataclass(frozen=True)
class IncomingMessage:
    """Mensaje normalizado: lo único que el agente conoce de quien escribe.

    `conversation_id` es una clave opaca: la arma el adaptador y el núcleo no la interpreta.
    Si hay `origen` pero no `foco`, llegó una referencia externa cuyo programa no se pudo identificar.
    """

    conversation_id: str
    user_id: str
    text: str
    foco: Foco | None = None
    origen: str = ""

    @property
    def session_key(self) -> str:
        return self.conversation_id
