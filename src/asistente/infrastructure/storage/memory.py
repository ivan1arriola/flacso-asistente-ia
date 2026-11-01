from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

from asistente.application.ports import Sesion
from asistente.application.retencion import (
    PoliticaRetencion,
    a_utc,
    aplicar_expiracion,
    tiene_registro_incierto_vigente,
)


class InMemorySessionStore:
    """Sesiones en memoria con expiración por inactividad y purga explícita."""

    def __init__(
        self,
        politica: PoliticaRetencion | None = None,
        ahora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sesiones: dict[str, Sesion] = {}
        self._updated_at: dict[str, datetime] = {}
        self._politica = politica or PoliticaRetencion()
        self._ahora = ahora

    async def load(self, session_key: str) -> Sesion:
        sesion = self._sesiones.get(session_key)
        if sesion is None:
            return Sesion()
        copia = replace(sesion, history=list(sesion.history))
        return aplicar_expiracion(
            copia, self._updated_at.get(session_key), self._ahora(), self._politica
        )

    async def save(self, session_key: str, sesion: Sesion) -> None:
        self._sesiones[session_key] = replace(sesion, history=list(sesion.history))
        self._updated_at[session_key] = a_utc(self._ahora()) or datetime.now(UTC)

    async def purge_older_than(
        self, cutoff: datetime, *, preservar_inciertos_hasta: datetime | None = None
    ) -> int:
        """Borra conversaciones inactivas desde `cutoff`, preservando pedidos con resultado
        remoto incierto dentro del plazo de conciliación. Devuelve cuántas borró."""
        cutoff_utc = a_utc(cutoff)
        assert cutoff_utc is not None
        limite_incierto = a_utc(preservar_inciertos_hasta) or (
            cutoff_utc - self._politica.ttl_conciliacion_incierto
        )
        a_borrar = [
            clave
            for clave, sesion in list(self._sesiones.items())
            if (instante := a_utc(self._updated_at.get(clave))) is not None
            and instante < cutoff_utc
            and not tiene_registro_incierto_vigente(sesion, instante, limite_incierto)
        ]
        for clave in a_borrar:
            self._sesiones.pop(clave, None)
            self._updated_at.pop(clave, None)
        return len(a_borrar)

    async def close(self) -> None:
        return None
