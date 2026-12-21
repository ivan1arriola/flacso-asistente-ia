"""Conversaciones silenciadas: el asistente deja de contestarles hasta que alguien las reanude.

Una fila por conversación. Cada vez que se vuelve a silenciar sube el `episodio`: así un botón de un aviso
viejo no actúa sobre un silencio nuevo. No se guardan textos ni nombres, solo el motivo y las señales.
"""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import (
    JSON, BigInteger, Boolean, Column, DateTime, Integer, MetaData, String, Table, func, select,
)
from sqlalchemy.ext.asyncio import create_async_engine

_metadata = MetaData()
silenciadas = Table(
    "meta_silenciadas", _metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("conversation_id", String(512), unique=True, nullable=False),
    Column("channel", String(20), nullable=False),
    Column("account_id", String(128), nullable=False),
    Column("motivo", String(20), nullable=False),  # rafaga | bot | manual
    Column("senales", JSON, nullable=False),  # p. ej. {"senales": ["eco", "menu"], "mensajes": 18, "minutos": 3}
    Column("estado", String(20), nullable=False, index=True),  # silenciada | reanudada
    Column("permanente", Boolean, nullable=False, default=False),
    Column("episodio", Integer, nullable=False, default=1),
    Column("desde", DateTime(timezone=True), nullable=False),
    Column("ultimo_mensaje", DateTime(timezone=True), nullable=False),
    Column("reanudada_por", String(80), nullable=False, default=""),
    Column("reanudada_en", DateTime(timezone=True)),
    Column("mensaje_id", BigInteger),  # el aviso de Telegram, para editarlo al decidir
)


def _fecha(valor: datetime | None) -> datetime | None:
    return valor.replace(tzinfo=UTC) if valor is not None and valor.tzinfo is None else valor  # SQLite no guarda la zona


def _fila(r) -> dict:
    fila = dict(r)
    for campo in ("desde", "ultimo_mensaje", "reanudada_en"):
        fila[campo] = _fecha(fila[campo])
    return fila


class SilenciadasStore:
    def __init__(self, url: str) -> None:
        if not url or ":memory:" in url and not url.startswith("sqlite"):
            raise ValueError("Se requiere una base SQL para las conversaciones silenciadas.")
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._ready = False
        self._lock = asyncio.Lock()

    async def inicializar(self) -> None:
        async with self._lock:
            if not self._ready:
                async with self._engine.begin() as conn:
                    await conn.run_sync(_metadata.create_all)
                self._ready = True

    async def silenciar(self, conversation_id: str, channel: str, account_id: str, motivo: str, senales: dict,
                        ahora: datetime, ultimo_mensaje: datetime, *, permanente: bool = False) -> dict:
        """Silencia la conversación (o la vuelve a silenciar) y devuelve la fila, con un episodio nuevo."""
        await self.inicializar()
        c = silenciadas.c
        async with self._lock, self._engine.begin() as conn:
            previa = (await conn.execute(select(silenciadas).where(c.conversation_id == conversation_id))).mappings().first()
            valores = dict(motivo=motivo, senales=senales, estado="silenciada", permanente=permanente, desde=ahora,
                           ultimo_mensaje=ultimo_mensaje, reanudada_por="", reanudada_en=None, mensaje_id=None)
            if previa is None:
                await conn.execute(silenciadas.insert().values(
                    conversation_id=conversation_id, channel=channel, account_id=account_id, episodio=1, **valores))
            else:
                await conn.execute(silenciadas.update().where(c.id == previa["id"]).values(
                    episodio=previa["episodio"] + 1, **valores))
            fila = (await conn.execute(select(silenciadas).where(c.conversation_id == conversation_id))).mappings().one()
            return _fila(fila)

    async def obtener(self, id: int) -> dict | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            fila = (await conn.execute(select(silenciadas).where(silenciadas.c.id == id))).mappings().first()
            return _fila(fila) if fila else None

    async def silenciada(self, conversation_id: str) -> dict | None:
        """La fila de la conversación si hoy está silenciada."""
        await self.inicializar()
        async with self._engine.connect() as conn:
            fila = (await conn.execute(select(silenciadas).where(
                silenciadas.c.conversation_id == conversation_id, silenciadas.c.estado == "silenciada",
            ))).mappings().first()
            return _fila(fila) if fila else None

    async def reanudada_en(self, conversation_id: str) -> datetime | None:
        """Cuándo se reanudó por última vez, si hoy no está silenciada."""
        await self.inicializar()
        async with self._engine.connect() as conn:
            valor = await conn.scalar(select(silenciadas.c.reanudada_en).where(
                silenciadas.c.conversation_id == conversation_id, silenciadas.c.estado == "reanudada"))
            return _fecha(valor)

    async def tocar(self, id: int, momento: datetime) -> None:
        """Anota que siguió escribiendo: el silencio automático cuenta desde su último mensaje."""
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(silenciadas.update().where(
                silenciadas.c.id == id, silenciadas.c.ultimo_mensaje < momento).values(ultimo_mensaje=momento))

    async def reanudar(self, id: int, episodio: int, quien: str, ahora: datetime) -> bool:
        """Atómico: dos toques seguidos no deciden dos veces, y un aviso viejo no toca un silencio nuevo."""
        await self.inicializar()
        c = silenciadas.c
        async with self._lock, self._engine.begin() as conn:
            r = await conn.execute(silenciadas.update().where(
                c.id == id, c.episodio == episodio, c.estado == "silenciada",
            ).values(estado="reanudada", reanudada_por=quien[:80], reanudada_en=ahora))
            return r.rowcount == 1

    async def hacer_permanente(self, id: int, episodio: int) -> bool:
        await self.inicializar()
        c = silenciadas.c
        async with self._lock, self._engine.begin() as conn:
            r = await conn.execute(silenciadas.update().where(
                c.id == id, c.episodio == episodio, c.estado == "silenciada", c.permanente.is_(False),
            ).values(permanente=True))
            return r.rowcount == 1

    async def fijar_mensaje(self, id: int, episodio: int, mensaje_id: int) -> None:
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(silenciadas.update().where(
                silenciadas.c.id == id, silenciadas.c.episodio == episodio).values(mensaje_id=mensaje_id))

    async def contar(self) -> int:
        await self.inicializar()
        async with self._engine.connect() as conn:
            return await conn.scalar(select(func.count()).where(silenciadas.c.estado == "silenciada"))

    async def siguiente(self, despues_de: int = 0) -> dict | None:
        """La silenciada que sigue a `despues_de` (por orden de id), aunque aquella ya esté resuelta."""
        await self.inicializar()
        async with self._engine.connect() as conn:
            fila = (await conn.execute(select(silenciadas).where(
                silenciadas.c.estado == "silenciada", silenciadas.c.id > despues_de,
            ).order_by(silenciadas.c.id).limit(1))).mappings().first()
            return _fila(fila) if fila else None

    async def listar(self, motivo: str | None = None, limite: int = 200) -> list[dict]:
        """Las silenciadas hoy, la más reciente primero; `motivo` filtra por rafaga, bot o manual."""
        await self.inicializar()
        consulta = select(silenciadas).where(silenciadas.c.estado == "silenciada")
        if motivo:
            consulta = consulta.where(silenciadas.c.motivo == motivo)
        async with self._engine.connect() as conn:
            filas = (await conn.execute(consulta.order_by(silenciadas.c.desde.desc()).limit(limite))).mappings()
            return [_fila(f) for f in filas]

    async def close(self) -> None:
        await self._engine.dispose()
