"""Recambio de configuración: lo guardado para una cuenta que ya no está configurada no se envía."""

from datetime import UTC, datetime

import pytest
from dobles_comentarios import ClienteFalso, GENERO, _armar, _comentario, _correr
from dobles_meta import ChatFicticio, TransporteFicticio

from asistente.infrastructure.meta.models import EventoMeta
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.meta.worker import ConsumidorMeta



def evento(id, account):
    return EventoMeta(
        key=f'messenger:{account}:message:{id}', event_id=id, channel='messenger', account_id=account,
        user_id='u1', text='consulta ficticia', occurred_at=datetime.now(UTC),
    )


CUENTAS_B = frozenset({('messenger', 'B')})


@pytest.fixture
async def store():
    s = MetaEventStore('sqlite+aiosqlite:///:memory:')
    yield s
    await s.close()


async def _consumidor(store, cuentas, transporte):
    return ConsumidorMeta(ChatFicticio(), store, {'messenger': transporte}, enviar=True, cuentas=cuentas)


async def test_evento_de_otra_cuenta_pendiente_va_a_revision_sin_enviarse(store):
    transporte = TransporteFicticio()
    await store.guardar_eventos([evento('a1', 'A')])
    consumidor = await _consumidor(store, CUENTAS_B, transporte)
    assert not await consumidor.paso()
    assert await store.estado('messenger:A:message:a1') == 'review'
    assert await store.revisiones() == [{'event_key': 'messenger:A:message:a1', 'codigo': 'account_not_configured'}]
    assert not transporte.enviados


async def test_evento_de_otra_cuenta_preparado_va_a_revision_sin_enviarse(store):
    transporte = TransporteFicticio()
    await store.guardar_eventos([evento('a1', 'A')])
    await (await _consumidor(store, None, transporte)).paso()  # prepara, sin filtro
    assert await store.estado('messenger:A:message:a1') == 'prepared'
    assert not await (await _consumidor(store, CUENTAS_B, transporte)).paso()
    assert await store.estado('messenger:A:message:a1') == 'review'
    assert not transporte.enviados


async def test_evento_de_la_cuenta_configurada_se_procesa(store):
    transporte = TransporteFicticio()
    await store.guardar_eventos([evento('b1', 'B'), evento('a1', 'A')])
    consumidor = await _consumidor(store, CUENTAS_B, transporte)
    while await consumidor.paso():
        pass
    assert await store.estado('messenger:B:message:b1') == 'done'
    assert await store.estado('messenger:A:message:a1') == 'review'
    assert len(transporte.enviados) == 1


async def test_recambio_de_token_con_el_mismo_id_procesa_normalmente(store):
    transporte = TransporteFicticio()
    await store.guardar_eventos([evento('a1', 'A')])
    consumidor = await _consumidor(store, frozenset({('messenger', 'A')}), transporte)
    while await consumidor.paso():
        pass
    assert await store.estado('messenger:A:message:a1') == 'done'
    assert len(transporte.enviados) == 1


async def test_comentario_de_otra_cuenta_pendiente_va_a_revision_sin_enviarse(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    consumidor.cuentas = frozenset({('instagram', 'otra')})
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert await store.estado('c1') == 'review'
        assert await store.revisiones() == [{'comentario_id': 'c1', 'codigo': 'account_not_configured'}]
        assert not cliente.enviados
    finally:
        await store.close()
        await sesiones.close()


async def test_comentario_preparado_de_otra_cuenta_va_a_revision_sin_enviarse(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await consumidor.paso()  # prepara, sin filtro
        assert await store.estado('c1') == 'prepared'
        consumidor.cuentas = frozenset({('instagram', 'otra')})
        await _correr(consumidor)
        assert await store.estado('c1') == 'review'
        assert not cliente.enviados
    finally:
        await store.close()
        await sesiones.close()


async def test_comentario_de_la_cuenta_configurada_o_con_mismo_id_se_procesa(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    consumidor.cuentas = frozenset({('instagram', 'ig1')})
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert await store.estado('c1') == 'done'
        assert [e[0] for e in cliente.enviados] == ['privado', 'publico']
    finally:
        await store.close()
        await sesiones.close()
