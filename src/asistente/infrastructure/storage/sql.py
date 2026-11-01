import asyncio
from datetime import UTC, datetime

from sqlalchemy import JSON, Column, DateTime, MetaData, String, Table, select
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from asistente.application.ports import Sesion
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
    """

    def __init__(self, url: str) -> None:
        self._engine: AsyncEngine = create_async_engine(url, pool_pre_ping=True)
        self._ready = False
        self._ready_lock = asyncio.Lock()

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
            data = (
                await conn.execute(
                    select(sesiones.c.data).where(sesiones.c.session_key == session_key)
                )
            ).scalar_one_or_none()
        return desde_dict(data) if data else Sesion()

    async def save(self, session_key: str, sesion: Sesion) -> None:
        await self._ensure_schema()
        insert = pg_insert if self._engine.dialect.name == "postgresql" else sqlite_insert
        values = {
            "session_key": session_key,
            "data": a_dict(sesion),
            "updated_at": datetime.now(UTC),
        }
        stmt = insert(sesiones).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["session_key"],
            set_={"data": stmt.excluded.data, "updated_at": stmt.excluded.updated_at},
        )
        async with self._engine.begin() as conn:
            await conn.execute(stmt)

    async def purge_older_than(self, cutoff: datetime) -> int:
        """Borra conversaciones inactivas desde `cutoff`. Devuelve cuántas."""
        await self._ensure_schema()
        async with self._engine.begin() as conn:
            result = await conn.execute(sesiones.delete().where(sesiones.c.updated_at < cutoff))
        return result.rowcount

    async def close(self) -> None:
        await self._engine.dispose()
