from dataclasses import replace

from asistente.application.ports import Sesion


class InMemorySessionStore:
    """Sesiones en memoria. Más adelante se reemplaza por SQLite sin tocar el agente."""

    def __init__(self) -> None:
        self._sesiones: dict[str, Sesion] = {}

    async def load(self, session_key: str) -> Sesion:
        sesion = self._sesiones.get(session_key)
        return replace(sesion, history=list(sesion.history)) if sesion else Sesion()

    async def save(self, session_key: str, sesion: Sesion) -> None:
        self._sesiones[session_key] = replace(sesion, history=list(sesion.history))
