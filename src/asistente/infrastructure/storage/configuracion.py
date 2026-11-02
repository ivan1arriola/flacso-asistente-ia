"""Configuración fijada desde el panel. Tiene prioridad sobre el `.env`.

Los secretos se guardan como texto, igual que en el `.env`: quedan dentro de la base y de sus copias de
respaldo, que deben protegerse como el `.env`. El historial registra quién cambió qué variable, nunca el valor.
"""

from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Text, delete, select
from sqlalchemy.ext.asyncio import create_async_engine

_metadata = MetaData()
ajustes = Table(
    "configuracion_panel", _metadata,
    Column("variable", String(64), primary_key=True),
    Column("valor", Text, nullable=False),
    Column("usuario", String(80), nullable=False),
    Column("actualizado_en", DateTime(timezone=True), nullable=False),
)
cambios = Table(
    "configuracion_cambios", _metadata,
    Column("orden", Integer, primary_key=True, autoincrement=True),
    Column("fecha", DateTime(timezone=True), nullable=False),
    Column("usuario", String(80), nullable=False),
    Column("variable", String(64), nullable=False),
    Column("accion", String(16), nullable=False),  # «cambio» o «restaurar» (vuelve al .env)
)


class ConfiguracionStore:
    def __init__(self, url: str) -> None:
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._ready = False

    async def _inicializar(self) -> None:
        if not self._ready:
            async with self._engine.begin() as conn:
                await conn.run_sync(_metadata.create_all)
            self._ready = True

    async def leer(self) -> dict[str, str]:
        await self._inicializar()
        async with self._engine.connect() as conn:
            return {r.variable: r.valor for r in await conn.execute(select(ajustes.c.variable, ajustes.c.valor))}

    async def guardar(self, valores: dict[str, str], restaurar: list[str], usuario: str) -> None:
        """Todo o nada: los valores nuevos, los que vuelven al `.env` y su historial."""
        await self._inicializar()
        ahora = datetime.now(UTC)
        async with self._engine.begin() as conn:
            for variable, valor in valores.items():
                await conn.execute(delete(ajustes).where(ajustes.c.variable == variable))
                await conn.execute(ajustes.insert().values(
                    variable=variable, valor=valor, usuario=usuario, actualizado_en=ahora,
                ))
            if restaurar:
                await conn.execute(delete(ajustes).where(ajustes.c.variable.in_(restaurar)))
            for variable, accion in [*((v, "cambio") for v in valores), *((v, "restaurar") for v in restaurar)]:
                await conn.execute(cambios.insert().values(
                    fecha=ahora, usuario=usuario, variable=variable, accion=accion,
                ))

    async def historial(self, limite: int = 20) -> list[dict]:
        await self._inicializar()
        async with self._engine.connect() as conn:
            filas = await conn.execute(select(cambios).order_by(cambios.c.orden.desc()).limit(limite))
            return [dict(f) for f in filas.mappings()]

    async def close(self) -> None:
        await self._engine.dispose()
