import asyncio
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import JSON, Column, DateTime, MetaData, String, Table, select
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from asistente.application.ports import Sesion
from asistente.application.retencion import (
    PoliticaRetencion,
    a_utc,
    aplicar_expiracion,
    tiene_registro_incierto_vigente,
)
from asistente.infrastructure.storage.serialization import a_dict, desde_dict

_metadata = MetaData()

sesiones = Table(
    "sesiones",
    _metadata,
    Column("session_key", String(255), primary_key=True),
    Column("data", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, index=True),
)


class SqlSessionStore:
    """Sesiones en una base SQL: PostgreSQL en producción, SQLite para desarrollo.

    Se elige por la URL (`postgresql+asyncpg://...` o `sqlite+aiosqlite:///...`).
    La tabla se crea sola la primera vez; si el esquema crece, pasar a Alembic.
    Restricción operativa actual: se asume una única instancia de aplicación (`KeyedLock`
    en memoria). Para múltiples instancias hará falta bloqueo transaccional que cubra todo
    el turno (lectura, ejecución y guardado).
    """

    def __init__(
        self,
        url: str,
        politica: PoliticaRetencion | None = None,
        ahora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._engine: AsyncEngine = create_async_engine(url, pool_pre_ping=True)
        self._ready = False
        self._ready_lock = asyncio.Lock()
        self._politica = politica or PoliticaRetencion()
        self._ahora = ahora

    async def _ensure_schema(self) -> None:
        if self._ready:
            return
        async with self._ready_lock:
            if not self._ready:
                async with self._engine.begin() as conn:
                    await conn.run_sync(_metadata.create_all)
                self._ready = True

    async def load(self, session_key: str) -> Sesion:
        await self._ensure_schema()
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(
                    select(sesiones.c.data, sesiones.c.updated_at).where(
                        sesiones.c.session_key == session_key
                    )
                )
            ).one_or_none()
        if row is None:
            return Sesion()
        sesion = desde_dict(row.data)
        return aplicar_expiracion(sesion, row.updated_at, self._ahora(), self._politica)

    async def save(self, session_key: str, sesion: Sesion) -> None:
        await self._ensure_schema()
        async with self._engine.begin() as conn:
            await self.guardar_en(conn, session_key, sesion)

    async def guardar_en(self, conn: AsyncConnection, session_key: str, sesion: Sesion) -> None:
        insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
        ahora_utc = a_utc(self._ahora()) or datetime.now(UTC)
        values = {
            "session_key": session_key,
            "data": a_dict(sesion),
            "updated_at": ahora_utc,
        }
        stmt = insert(sesiones).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["session_key"],
            set_={"data": stmt.excluded.data, "updated_at": stmt.excluded.updated_at},
        )
        await conn.execute(stmt)

    async def purge_older_than(
        self, cutoff: datetime, *, preservar_inciertos_hasta: datetime | None = None
    ) -> int:
        """Borra conversaciones inactivas desde `cutoff`, preservando pedidos con resultado
        remoto incierto dentro del plazo de conciliación. Devuelve cuántas borró."""
        await self._ensure_schema()
        cutoff_utc = a_utc(cutoff)
        assert cutoff_utc is not None
        limite_incierto = a_utc(preservar_inciertos_hasta) or (
            cutoff_utc - self._politica.ttl_conciliacion_incierto
        )
        async with self._engine.begin() as conn:
            filas = (
                await conn.execute(
                    select(sesiones.c.session_key, sesiones.c.data, sesiones.c.updated_at).where(
                        sesiones.c.updated_at < cutoff_utc
                    )
                )
            ).all()
            a_borrar = [
                f.session_key
                for f in filas
                if not tiene_registro_incierto_vigente(f.data, f.updated_at, limite_incierto)
            ]
            if not a_borrar:
                return 0
            result = await conn.execute(
                sesiones.delete().where(sesiones.c.session_key.in_(a_borrar))
            )
        return result.rowcount or 0

    async def close(self) -> None:
        await self._engine.dispose()
