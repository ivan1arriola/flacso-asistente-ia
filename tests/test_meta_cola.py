from datetime import UTC, datetime, timedelta

import pytest

from asistente.infrastructure.meta.models import EventoMeta
from asistente.infrastructure.meta.store import ColaLlena, MetaEventStore


def evento(id='m1', user='u1', account='p1'):
    return EventoMeta(
        key=f'messenger:{account}:message:{id}', event_id=id, channel='messenger',
        account_id=account, user_id=user, text='consulta ficticia',
        occurred_at=datetime.now(UTC),
    )


async def test_eventos_duplicados_y_orden_persisten_tras_reabrir(tmp_path):
    url = f'sqlite+aiosqlite:///{tmp_path / "cola.db"}'
    store = MetaEventStore(url)
    assert await store.guardar_eventos([evento('m1'), evento('m2')]) == 2
    assert await store.guardar_eventos([evento('m1')]) == 0
    await store.close()
    store = MetaEventStore(url)
    try:
        primero = await store.reclamar()
        assert primero.event_id == 'm1'
        assert await store.estado(primero.key) == 'processing'
        await store.recuperar_interrumpidos()
        assert await store.estado(primero.key) == 'review'
        assert (await store.reclamar()).event_id == 'm2'
    finally:
        await store.close()


async def test_cola_llena_no_confirma_un_lote_parcial():
    store = MetaEventStore('sqlite+aiosqlite:///:memory:', max_pendientes=1)
    try:
        with pytest.raises(ColaLlena):
            await store.guardar_eventos([evento('m1'), evento('m2')])
        assert await store.reclamar() is None
    finally:
        await store.close()


async def test_envio_interrumpido_no_repite_partes_confirmadas():
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    e = evento()
    try:
        await store.guardar_eventos([e])
        await store.reclamar()
        await store.preparar(e.key, [{'tipo': 'MensajeTexto', 'texto': 'a'}, {'tipo': 'MensajeTexto', 'texto': 'b'}])
        await store.reservar_parte(e.key, 0)
        await store.resultado_parte(e.key, 0, 'enviada', 'remote1')
        await store.reservar_parte(e.key, 1)
        await store.recuperar_interrumpidos()
        assert await store.estado(e.key) == 'review'
        partes = await store.partes(e.key)
        assert [p['status'] for p in partes] == ['sent', 'uncertain']
        assert await store.siguiente_preparado() is None
    finally:
        await store.close()


async def test_cierre_operativo_libera_cupo_sin_reenviar_y_conserva_dedupe():
    store = MetaEventStore('sqlite+aiosqlite:///:memory:', max_pendientes=1)
    e = evento()
    try:
        await store.guardar_eventos([e])
        await store.reclamar()
        await store.marcar(e.key, 'review', 'processing_interrupted')
        assert await store.cerrar_revision(e.key)
        assert not await store.cerrar_revision(e.key)
        assert await store.guardar_eventos([e]) == 0
        assert await store.guardar_eventos([evento('otro')]) == 1
        assert await store.estado(e.key) == 'resolved'
    finally:
        await store.close()
