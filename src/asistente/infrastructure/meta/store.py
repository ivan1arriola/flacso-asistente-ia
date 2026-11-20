"""Bandejas durables del adaptador. Operación restringida a una instancia."""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import JSON, Column, DateTime, Integer, MetaData, String, Table, Text, func, inspect, select
from sqlalchemy.ext.asyncio import create_async_engine

from asistente.infrastructure.meta.models import EventoMeta

_metadata = MetaData()
_CAMPOS_REFERENCIA = (
    'referencia_tipo', 'referencia_id', 'referencia_titulo', 'referencia_post_id', 'referencia_ref',
)
inbox = Table(
    'meta_inbox', _metadata,
    Column('orden', Integer, primary_key=True, autoincrement=True),
    Column('event_key', String(512), unique=True, nullable=False),
    Column('event_id', Text, nullable=False),
    Column('channel', String(20), nullable=False),
    Column('account_id', String(128), nullable=False),
    Column('user_id', String(128), nullable=False),
    Column('text', Text, nullable=False),
    Column('occurred_at', DateTime(timezone=True), nullable=False),
    Column('status', String(20), nullable=False, index=True),
    Column('codigo', String(64), nullable=False, default=''),
    *(Column(campo, Text, nullable=False, server_default='') for campo in _CAMPOS_REFERENCIA),
)
outbox = Table(
    'meta_outbox', _metadata,
    Column('event_key', String(512), primary_key=True),
    Column('parte', Integer, primary_key=True),
    Column('mensaje', JSON, nullable=False),
    Column('status', String(20), nullable=False),
    Column('remote_id', Text, nullable=False, default=''),
)


class ColaLlena(Exception):
    pass


def _inicializar(conn) -> None:
    _metadata.create_all(conn)
    columnas = {c['name'] for c in inspect(conn).get_columns(inbox.name)}
    for campo in _CAMPOS_REFERENCIA:
        if campo not in columnas:
            conn.exec_driver_sql(f"ALTER TABLE meta_inbox ADD COLUMN {campo} TEXT NOT NULL DEFAULT ''")


def _evento(row) -> EventoMeta:
    fecha = row['occurred_at']
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=UTC)
    return EventoMeta(
        key=row['event_key'], event_id=row['event_id'], channel=row['channel'],
        account_id=row['account_id'], user_id=row['user_id'], text=row['text'],
        occurred_at=fecha, **{campo: row[campo] for campo in _CAMPOS_REFERENCIA},
    )


class MetaEventStore:
    def __init__(self, url: str, max_pendientes: int = 1000) -> None:
        if not url or ':memory:' in url and not url.startswith('sqlite'):
            raise ValueError('Se requiere una base SQL para la bandeja Meta.')
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._max = max_pendientes
        self._ready = False
        self._lock = asyncio.Lock()

    async def inicializar(self) -> None:
        async with self._lock:
            if not self._ready:
                async with self._engine.begin() as conn:
                    await conn.run_sync(_inicializar)
                self._ready = True

    async def guardar_eventos(self, eventos: list[EventoMeta]) -> int:
        await self.inicializar()
        unicos = {e.key: e for e in eventos}
        if not unicos:
            return 0
        async with self._lock, self._engine.begin() as conn:
            existentes = set((await conn.execute(
                select(inbox.c.event_key).where(inbox.c.event_key.in_(unicos))
            )).scalars())
            nuevos = [e for k, e in unicos.items() if k not in existentes]
            if not nuevos:
                return 0
            pendientes = await conn.scalar(select(func.count()).select_from(inbox).where(
                inbox.c.status.in_(['pending', 'processing', 'prepared', 'review'])
            ))
            if pendientes + len(nuevos) > self._max:
                raise ColaLlena()
            for e in nuevos:
                await conn.execute(inbox.insert().values(
                    event_key=e.key, event_id=e.event_id, channel=e.channel,
                    account_id=e.account_id, user_id=e.user_id, text=e.text,
                    occurred_at=e.occurred_at, status='pending', codigo='',
                    **{campo: getattr(e, campo) for campo in _CAMPOS_REFERENCIA},
                ))
            return len(nuevos)

    async def reclamar(self) -> EventoMeta | None:
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            row = (await conn.execute(select(inbox).where(
                inbox.c.status == 'pending'
            ).order_by(inbox.c.orden).limit(1))).mappings().first()
            if row is None:
                return None
            await conn.execute(inbox.update().where(inbox.c.event_key == row['event_key']).values(
                status='processing'
            ))
            return _evento(row)

    async def preparar(self, key: str, mensajes: list[dict]) -> None:
        async with self._lock, self._engine.begin() as conn:
            for numero, mensaje in enumerate(mensajes):
                await conn.execute(outbox.insert().values(
                    event_key=key, parte=numero, mensaje=mensaje, status='pending', remote_id='',
                ))
            await conn.execute(inbox.update().where(inbox.c.event_key == key).values(
                status='prepared' if mensajes else 'done'
            ))

    async def siguiente_preparado(self) -> EventoMeta | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            row = (await conn.execute(select(inbox).where(
                inbox.c.status == 'prepared',
                inbox.c.event_key.in_(select(outbox.c.event_key).where(outbox.c.status == 'pending')),
            ).order_by(inbox.c.orden).limit(1))).mappings().first()
            return _evento(row) if row else None

    async def partes(self, key: str) -> list[dict]:
        async with self._engine.connect() as conn:
            return [dict(r) for r in (await conn.execute(select(outbox).where(
                outbox.c.event_key == key
            ).order_by(outbox.c.parte))).mappings()]

    async def reservar_parte(self, key: str, parte: int) -> bool:
        async with self._lock, self._engine.begin() as conn:
            result = await conn.execute(outbox.update().where(
                outbox.c.event_key == key, outbox.c.parte == parte, outbox.c.status == 'pending'
            ).values(status='sending'))
            return result.rowcount == 1

    async def resultado_parte(self, key: str, parte: int, estado: str, remote_id: str = '') -> None:
        estados = {'enviada': 'sent', 'rechazada': 'rejected', 'incierta': 'uncertain', 'simulada': 'simulated'}
        status = estados[estado]
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(outbox.update().where(
                outbox.c.event_key == key, outbox.c.parte == parte
            ).values(status=status, remote_id=remote_id))
            if status in ('rejected', 'uncertain'):
                await conn.execute(inbox.update().where(inbox.c.event_key == key).values(
                    status='review', codigo='send_' + status,
                ))
            else:
                sin_terminar = await conn.scalar(select(func.count()).select_from(outbox).where(
                    outbox.c.event_key == key, outbox.c.status.not_in(['sent', 'simulated'])
                ))
                if not sin_terminar:
                    await conn.execute(inbox.update().where(inbox.c.event_key == key).values(
                        status='simulated' if status == 'simulated' else 'done'
                    ))

    async def marcar(self, key: str, status: str, codigo: str) -> None:
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(inbox.update().where(inbox.c.event_key == key).values(
                status=status, codigo=codigo,
            ))

    async def estado(self, key: str) -> str | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            return await conn.scalar(select(inbox.c.status).where(inbox.c.event_key == key))

    async def recuperar_interrumpidos(self) -> None:
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(inbox.update().where(inbox.c.status == 'processing').values(
                status='review', codigo='processing_interrupted'
            ))
            keys = select(outbox.c.event_key).where(outbox.c.status == 'sending')
            await conn.execute(inbox.update().where(inbox.c.event_key.in_(keys)).values(
                status='review', codigo='send_interrupted'
            ))
            await conn.execute(outbox.update().where(outbox.c.status == 'sending').values(status='uncertain'))

    async def recuentos(self) -> dict[str, int]:
        await self.inicializar()
        async with self._engine.connect() as conn:
            rows = await conn.execute(select(inbox.c.status, func.count()).group_by(inbox.c.status))
            return dict(rows.all())

    async def cerrar_revision(self, key: str) -> bool:
        """Cierre operativo explícito, sin reintentar registros ni envíos inciertos."""
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            result = await conn.execute(inbox.update().where(
                inbox.c.event_key == key, inbox.c.status == 'review'
            ).values(status='resolved', codigo='operator_resolved'))
            return result.rowcount == 1

    async def revisiones(self) -> list[dict]:
        """Identificadores técnicos para operación local, sin textos ni destinatarios."""
        await self.inicializar()
        async with self._engine.connect() as conn:
            rows = await conn.execute(select(inbox.c.event_key, inbox.c.codigo).where(
                inbox.c.status == 'review'
            ).order_by(inbox.c.orden).limit(100))
            return [dict(r) for r in rows.mappings()]

    async def close(self) -> None:
        await self._engine.dispose()
