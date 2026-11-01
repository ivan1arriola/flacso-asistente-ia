from collections.abc import Callable
from datetime import datetime

from asistente.domain.eventos import Evento
from asistente.domain.ports import EventosRepository


class ListarEventos:
    def __init__(self, eventos: EventosRepository, ahora: Callable[[], datetime]) -> None:
        self._eventos = eventos
        self._ahora = ahora

    async def ejecutar(
        self, consulta: str = "", solo_proximos: bool = True, limite: int = 5
    ) -> list[Evento]:
        ahora = self._ahora()
        eventos = await self._eventos.listar(
            texto=consulta.strip() or None,
            desde=ahora if solo_proximos else None,
            limite=limite,
        )
        if solo_proximos:
            eventos = [e for e in eventos if e.inicio is not None and e.inicio >= ahora]
        return sorted(eventos, key=lambda e: e.inicio or datetime.max.replace(tzinfo=ahora.tzinfo))[
            :limite
        ]
