"""Bandejas durables del adaptador. Operación restringida a una instancia."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    JSON, Column, DateTime, Index, Integer, MetaData, String, Table, Text, and_, cast, func, inspect, not_, or_, select,
)
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from asistente.application.formato import enmascarar_datos_personales
from asistente.infrastructure.meta.models import AnuncioMeta, EventoMeta

_metadata = MetaData()
_CAMPOS_REFERENCIA = (
    'referencia_tipo', 'referencia_id', 'referencia_titulo', 'referencia_post_id', 'referencia_ref', 'referencia_codigo',
)
_SIN_REFERENCIA = dict.fromkeys(_CAMPOS_REFERENCIA, '')
_VENTANA_ATRIBUCION = timedelta(minutes=5)
_TOLERANCIA_ATRIBUCION = timedelta(seconds=10)
_ATRIBUCION = 'ad_referral'
_ESTADOS_ACTIVOS = ('pending', 'processing', 'prepared', 'review', 'attribution')
_ESTADOS_TERMINALES = ('done', 'simulated', 'ignored', 'expired', 'resolved')
_PARTES_ENTREGADAS = ('sent', 'simulated')
inbox = Table(
    'meta_inbox', _metadata,
    Column('orden', Integer, primary_key=True, autoincrement=True),
    Column('event_key', String(512), unique=True, nullable=False),
    Column('event_id', Text, nullable=False),
    Column('channel', String(20), nullable=False),
    Column('account_id', String(128), nullable=False),
    Column('user_id', String(128), nullable=False),
    Column('text', Text, nullable=False),
    Column('tipo_entrada', Text, nullable=False, server_default=''),
    Column('occurred_at', DateTime(timezone=True), nullable=False),
    Column('status', String(20), nullable=False, index=True),
    Column('codigo', String(64), nullable=False, default=''),
    *(Column(campo, Text, nullable=False, server_default='') for campo in _CAMPOS_REFERENCIA),
)
# Para contar los mensajes recientes de una conversación (freno de ráfagas).
_indice_conversacion = Index(
    'ix_meta_inbox_conversacion', inbox.c.channel, inbox.c.account_id, inbox.c.user_id, inbox.c.occurred_at,
)
_RETENCION_ANUNCIO = timedelta(days=30)
anuncios = Table(
    'meta_anuncio', _metadata,
    Column('conversacion', String(512), primary_key=True),
    Column('ad_id', String(64), nullable=False),
    Column('anuncio', Text, nullable=False, server_default=''),
    Column('conjunto', Text, nullable=False, server_default=''),
    Column('campana', Text, nullable=False, server_default=''),
    Column('visto', DateTime(timezone=True), nullable=False),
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
    _indice_conversacion.create(conn, checkfirst=True)  # create_all no agrega índices a una tabla que ya existía
    columnas = {c['name'] for c in inspect(conn).get_columns(inbox.name)}
    for campo in (*_CAMPOS_REFERENCIA, 'tipo_entrada'):
        if campo not in columnas:
            conn.exec_driver_sql(f"ALTER TABLE meta_inbox ADD COLUMN {campo} TEXT NOT NULL DEFAULT ''")
    conn.execute(inbox.update().where(
        inbox.c.event_id.like('local-referral-%'), inbox.c.referencia_tipo == 'anuncio',
        inbox.c.text == '', inbox.c.status.in_(('pending', 'prepared')),
    ).values(
        status='done', codigo=_ATRIBUCION, **_SIN_REFERENCIA,
    ))
    conn.execute(inbox.update().where(
        inbox.c.status.not_in(('pending', 'processing', 'attribution')),
        or_(*(inbox.c[campo] != '' for campo in _CAMPOS_REFERENCIA)),
    ).values(**_SIN_REFERENCIA))


def _evento(row) -> EventoMeta:
    fecha = row['occurred_at']
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=UTC)
    return EventoMeta(
        key=row['event_key'], event_id=row['event_id'], channel=row['channel'],
        account_id=row['account_id'], user_id=row['user_id'], text=row['text'],
        occurred_at=fecha, tipo_entrada=row.get('tipo_entrada', ''),
        **{campo: row[campo] for campo in _CAMPOS_REFERENCIA},
    )


async def _vaciar_cuerpos(conn: AsyncConnection, filtro) -> None:
    claves = select(inbox.c.event_key).where(filtro)
    await conn.execute(outbox.update().where(
        outbox.c.event_key.in_(claves), cast(outbox.c.mensaje, Text) != '{}',
    ).values(mensaje={}))
    await conn.execute(inbox.update().where(filtro, inbox.c.text != '').values(text=''))


async def _pasar_a_revision(conn: AsyncConnection, filtro, codigo: str) -> None:
    filas = await conn.execute(select(inbox.c.event_key, inbox.c.text).where(filtro))
    for clave, texto in filas:
        await conn.execute(inbox.update().where(inbox.c.event_key == clave).values(
            status='review', codigo=codigo, text=enmascarar_datos_personales(texto), **_SIN_REFERENCIA,
        ))


def _conversacion(evento: EventoMeta):
    return (
        inbox.c.channel == evento.channel, inbox.c.account_id == evento.account_id,
        inbox.c.user_id == evento.user_id,
    )


async def _vincular_atribuciones(conn, nuevos: list[EventoMeta]) -> None:
    candidatas = {}
    for evento in nuevos:
        if evento.solo_atribucion:
            continue
        filas = await conn.execute(select(inbox).where(
            *_conversacion(evento), inbox.c.status == 'attribution',
            inbox.c.occurred_at.between(
                evento.occurred_at - _TOLERANCIA_ATRIBUCION, evento.occurred_at + _TOLERANCIA_ATRIBUCION,
            ),
        ))
        candidatas.update((fila['event_key'], _evento(fila)) for fila in filas.mappings())
    for evento in nuevos:
        if evento.solo_atribucion:
            candidatas[evento.key] = evento
    for evento in sorted(candidatas.values(), key=lambda e: e.occurred_at, reverse=True):
        mensaje = (await conn.execute(select(inbox.c.event_key).where(
            *_conversacion(evento), inbox.c.codigo != _ATRIBUCION,
            inbox.c.event_id.not_like('local-referral-%'),
            inbox.c.status == 'pending',
            inbox.c.referencia_tipo == '',
            inbox.c.occurred_at.between(
                evento.occurred_at - _TOLERANCIA_ATRIBUCION, evento.occurred_at + _TOLERANCIA_ATRIBUCION,
            ),
        ).order_by(inbox.c.occurred_at, inbox.c.orden).limit(1))).mappings().first()
        if mensaje is None:
            continue
        filtro = inbox.c.event_key == evento.key
        referencia = select(*(inbox.c[campo] for campo in _CAMPOS_REFERENCIA)).where(filtro)
        valores = (await conn.execute(referencia)).mappings().one()
        await conn.execute(inbox.update().where(inbox.c.event_key == mensaje['event_key']).values(**valores))
        await conn.execute(inbox.update().where(filtro).values(status='done', text='', **_SIN_REFERENCIA))


class MetaEventStore:
    def __init__(self, url: str, max_pendientes: int = 1000, *, retencion_revision: timedelta | None = None) -> None:
        if not url or ':memory:' in url and not url.startswith('sqlite'):
            raise ValueError('Se requiere una base SQL para la bandeja Meta.')
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._max = max_pendientes
        self._ready = False
        self._lock = asyncio.Lock()
        self._retencion_revision = retencion_revision
        self._proxima_limpieza: datetime | None = None

    async def inicializar(self) -> None:
        async with self._lock:
            if not self._ready:
                async with self._engine.begin() as conn:
                    await conn.run_sync(_inicializar)
                    await _vaciar_cuerpos(conn, inbox.c.status.in_(_ESTADOS_TERMINALES))
                    await conn.execute(outbox.update().where(
                        outbox.c.status.in_(_PARTES_ENTREGADAS), cast(outbox.c.mensaje, Text) != '{}',
                    ).values(mensaje={}))
                    await self._limpiar_revisiones(conn, datetime.now(UTC))
                self._ready = True

    async def guardar_anuncio(self, conversacion: str, anuncio: AnuncioMeta, ahora: datetime | None = None) -> None:
        """Recuerda el último anuncio de la conversación (sin texto de la persona) para atribuir su consulta."""
        await self.inicializar()
        ahora = ahora or datetime.now(UTC)
        valores = dict(ad_id=anuncio.ad_id, anuncio=anuncio.anuncio, conjunto=anuncio.conjunto,
                       campana=anuncio.campana, visto=ahora)
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(anuncios.delete().where(anuncios.c.visto < ahora - _RETENCION_ANUNCIO))
            actualizado = await conn.execute(
                anuncios.update().where(anuncios.c.conversacion == conversacion).values(**valores))
            if not actualizado.rowcount:
                await conn.execute(anuncios.insert().values(conversacion=conversacion, **valores))

    async def anuncio_de(self, conversacion: str, ahora: datetime | None = None) -> AnuncioMeta | None:
        await self.inicializar()
        ahora = ahora or datetime.now(UTC)
        async with self._lock, self._engine.connect() as conn:
            fila = (await conn.execute(select(anuncios).where(
                anuncios.c.conversacion == conversacion,
                anuncios.c.visto >= ahora - _RETENCION_ANUNCIO,
            ))).mappings().first()
        if fila is None:
            return None
        return AnuncioMeta(fila['ad_id'], fila['anuncio'], fila['conjunto'], fila['campana'])

    async def _limpiar_revisiones(self, conn: AsyncConnection, ahora: datetime) -> None:
        if self._retencion_revision is not None:
            filtro = (inbox.c.status == 'review') & (inbox.c.occurred_at <= ahora - self._retencion_revision)
            await _vaciar_cuerpos(conn, filtro)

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
                inbox.c.status.in_(_ESTADOS_ACTIVOS)
            ))
            if pendientes + len(nuevos) > self._max:
                raise ColaLlena()
            for e in nuevos:
                referencia = {campo: getattr(e, campo) for campo in _CAMPOS_REFERENCIA}
                for campo in ('referencia_titulo', 'referencia_ref'):
                    referencia[campo] = enmascarar_datos_personales(referencia[campo])[:500]
                await conn.execute(inbox.insert().values(
                    event_key=e.key, event_id=e.event_id, channel=e.channel,
                    account_id=e.account_id, user_id=e.user_id, text=e.text, tipo_entrada=e.tipo_entrada,
                    occurred_at=e.occurred_at, status='attribution' if e.solo_atribucion else 'pending',
                    codigo=_ATRIBUCION if e.solo_atribucion else '', **referencia,
                ))
            await _vincular_atribuciones(conn, nuevos)
            return len(nuevos)

    async def reclamar(self, ahora: datetime | None = None) -> EventoMeta | None:
        await self.inicializar()
        limpiar = False
        async with self._lock, self._engine.begin() as conn:
            if ahora is not None:
                if self._retencion_revision is not None and (
                    self._proxima_limpieza is None or ahora >= self._proxima_limpieza
                ):
                    await self._limpiar_revisiones(conn, ahora)
                    limpiar = True
                await conn.execute(inbox.update().where(
                    inbox.c.status == 'attribution', inbox.c.occurred_at < ahora - _VENTANA_ATRIBUCION,
                ).values(status='expired', text='', **_SIN_REFERENCIA))
                # Un anuncio que ningún mensaje reclamó en la tolerancia se responde solo (ficha o menú).
                await conn.execute(inbox.update().where(
                    inbox.c.status == 'attribution', inbox.c.occurred_at < ahora - _TOLERANCIA_ATRIBUCION,
                ).values(status='pending', codigo=''))
            row = (await conn.execute(select(inbox).where(
                inbox.c.status == 'pending'
            ).order_by(inbox.c.orden).limit(1))).mappings().first()
            if row is not None:
                await conn.execute(inbox.update().where(inbox.c.event_key == row['event_key']).values(
                    status='processing'
                ))
        if limpiar:
            self._proxima_limpieza = ahora + timedelta(hours=1)
        return _evento(row) if row is not None else None

    async def descartar_ajenas(self, cuentas: frozenset[tuple[str, str]]) -> None:
        """Pendientes y preparados de una cuenta que ya no está configurada: a revisión, sin enviarse."""
        propias = or_(*(and_(inbox.c.channel == c, inbox.c.account_id == a) for c, a in cuentas))
        async with self._lock, self._engine.begin() as conn:
            await _pasar_a_revision(conn, inbox.c.status.in_(('pending', 'prepared')) & not_(propias), 'account_not_configured')

    async def preparar(
        self, key: str, mensajes: list[dict], *, guardar_sesion: Callable[[AsyncConnection], Awaitable[None]] | None = None,
    ) -> None:
        async with self._lock, self._engine.begin() as conn:
            for numero, mensaje in enumerate(mensajes):
                await conn.execute(outbox.insert().values(
                    event_key=key, parte=numero, mensaje=mensaje, status='pending', remote_id='',
                ))
            if guardar_sesion is not None:
                await guardar_sesion(conn)
            await conn.execute(inbox.update().where(inbox.c.event_key == key).values(
                status='prepared' if mensajes else 'done', **_SIN_REFERENCIA,
                **({} if mensajes else {'text': ''}),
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
            valores = {'mensaje': {}} if status in _PARTES_ENTREGADAS else {}
            await conn.execute(outbox.update().where(
                outbox.c.event_key == key, outbox.c.parte == parte
            ).values(status=status, remote_id=remote_id, **valores))
            if status in ('rejected', 'uncertain'):
                await _pasar_a_revision(conn, inbox.c.event_key == key, 'send_' + status)
            else:
                sin_terminar = await conn.scalar(select(func.count()).select_from(outbox).where(
                    outbox.c.event_key == key, outbox.c.status.not_in(_PARTES_ENTREGADAS)
                ))
                if not sin_terminar:
                    await conn.execute(inbox.update().where(inbox.c.event_key == key).values(
                        status='simulated' if status == 'simulated' else 'done', text='', **_SIN_REFERENCIA,
                    ))

    async def marcar(self, key: str, status: str, codigo: str) -> None:
        filtro = inbox.c.event_key == key
        async with self._lock, self._engine.begin() as conn:
            if status == 'review':
                await _pasar_a_revision(conn, filtro, codigo)
                return
            await conn.execute(inbox.update().where(filtro).values(
                status=status, codigo=codigo, **_SIN_REFERENCIA,
            ))
            if status in _ESTADOS_TERMINALES:
                await _vaciar_cuerpos(conn, filtro)

    async def contar_recientes(self, evento: EventoMeta, minutos: float, desde: datetime | None = None) -> int:
        """Mensajes de la conversación en los `minutos` que terminan en `evento` (incluido). Cuenta también lo ya ignorado."""
        await self.inicializar()
        async with self._engine.connect() as conn:
            return await conn.scalar(select(func.count()).select_from(inbox).where(
                *_conversacion(evento), inbox.c.codigo != _ATRIBUCION, inbox.c.event_id.not_like('local-referral-%'),
                inbox.c.occurred_at > evento.occurred_at - timedelta(minutes=minutos),
                inbox.c.occurred_at <= evento.occurred_at,
                *((inbox.c.occurred_at > desde,) if desde is not None else ()),
            ))

    async def estado(self, key: str) -> str | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            return await conn.scalar(select(inbox.c.status).where(inbox.c.event_key == key))

    async def recuperar_interrumpidos(self) -> None:
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            await _pasar_a_revision(conn, inbox.c.status == 'processing', 'processing_interrupted')
            keys = select(outbox.c.event_key).where(outbox.c.status == 'sending')
            await _pasar_a_revision(conn, inbox.c.event_key.in_(keys), 'send_interrupted')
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
            ).values(status='resolved', codigo='operator_resolved', **_SIN_REFERENCIA))
            if result.rowcount == 1:
                await _vaciar_cuerpos(conn, inbox.c.event_key == key)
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
