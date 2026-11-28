import sqlite3
from contextlib import closing
from dataclasses import replace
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


async def test_inicializacion_actualiza_bandeja_vieja_y_es_idempotente(tmp_path):
    archivo = tmp_path / 'meta.db'
    with closing(sqlite3.connect(archivo)) as conn, conn:
        conn.executescript("""
            CREATE TABLE meta_inbox (
                orden INTEGER PRIMARY KEY, event_key VARCHAR(512) UNIQUE NOT NULL,
                event_id TEXT NOT NULL, channel VARCHAR(20) NOT NULL, account_id VARCHAR(128) NOT NULL,
                user_id VARCHAR(128) NOT NULL, text TEXT NOT NULL, occurred_at DATETIME NOT NULL,
                status VARCHAR(20) NOT NULL, codigo VARCHAR(64) NOT NULL
            );
            INSERT INTO meta_inbox VALUES
                (1, 'clave-vieja', 'mid-viejo', 'instagram', '1', '2', 'Sí, confirmo el envío',
                '2026-11-01 12:00:00', 'pending', '');
        """)

    url = f'sqlite+aiosqlite:///{archivo}'
    nuevo = replace(evento(), referencia_tipo='anuncio', referencia_id='123',
                    referencia_titulo='Diploma', referencia_post_id='456', referencia_ref='campaña', tipo_entrada='message')
    store = MetaEventStore(url)
    try:
        anterior = await store.reclamar()
        assert anterior.event_id == 'mid-viejo'
        assert anterior.tipo_entrada == '' and anterior.text == 'Sí, confirmo el envío'
        assert (anterior.referencia_tipo, anterior.referencia_id, anterior.referencia_titulo) == ('', '', '')
        assert await store.guardar_eventos([nuevo]) == 1
    finally:
        await store.close()
    store = MetaEventStore(url)
    try:
        assert await store.reclamar() == nuevo
    finally:
        await store.close()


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


@pytest.mark.parametrize('estado', ['done', 'expired', 'review'])
async def test_metadatos_se_enmascaran_y_se_vacian_al_cerrar(tmp_path, estado):
    archivo = tmp_path / 'privacidad.db'
    store = MetaEventStore(f'sqlite+aiosqlite:///{archivo}')
    e = replace(evento(), referencia_titulo='Diploma: otra@ejemplo.test, +598 99 123 456',
                referencia_ref='contacto@ejemplo.test')
    try:
        await store.guardar_eventos([e])
        with closing(sqlite3.connect(archivo)) as conn:
            assert conn.execute('SELECT referencia_titulo, referencia_ref FROM meta_inbox').fetchone() == (
                'Diploma: (correo), (teléfono)', '(correo)',
            )
        assert await store.reclamar()
        if estado == 'done':
            await store.preparar(e.key, [])
        else:
            await store.marcar(e.key, estado, 'test')
        with closing(sqlite3.connect(archivo)) as conn:
            assert conn.execute('SELECT referencia_titulo, referencia_ref, status FROM meta_inbox').fetchone() == (
                '', '', estado,
            )
        assert await store.guardar_eventos([e]) == 0
    finally:
        await store.close()


async def test_atribucion_expira_y_se_limita_a_cuenta_y_conversacion():
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    ahora = datetime.now(UTC)
    ref = replace(evento('ref'), occurred_at=ahora, solo_atribucion=True,
                  referencia_tipo='anuncio', referencia_ref='campaña')
    otra_cuenta = replace(evento('otra', account='p2'), occurred_at=ahora)
    otra_persona = replace(evento('otro', user='u2'), occurred_at=ahora)
    siguiente = replace(evento('tarde'), occurred_at=ahora + timedelta(minutes=6))
    try:
        await store.guardar_eventos([ref, otra_cuenta, otra_persona, siguiente])
        for esperado in (otra_cuenta, otra_persona, siguiente):
            assert await store.reclamar(siguiente.occurred_at) == esperado
        assert await store.estado(ref.key) == 'expired'
        assert await store.guardar_eventos([ref]) == 0
    finally:
        await store.close()


async def test_anuncio_sin_mensaje_pasa_a_pendiente_recien_despues_de_la_tolerancia():
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    ref = replace(evento('ref'), text='', solo_atribucion=True, referencia_tipo='anuncio', referencia_id='123')
    try:
        await store.guardar_eventos([ref])
        assert await store.reclamar(ref.occurred_at + timedelta(seconds=5)) is None
        reclamado = await store.reclamar(ref.occurred_at + timedelta(seconds=11))
        assert (reclamado.key, reclamado.referencia_tipo, reclamado.text) == (ref.key, 'anuncio', '')
    finally:
        await store.close()


@pytest.mark.parametrize('desfase_ms', [-1000, 1])
async def test_referral_ignora_mensaje_terminado_y_se_asocia_al_pendiente(desfase_ms):
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    primero = evento('primero')
    ref = replace(evento('ref'), occurred_at=primero.occurred_at + timedelta(milliseconds=desfase_ms),
                  solo_atribucion=True, referencia_tipo='anuncio', referencia_id='123')
    segundo = replace(evento('segundo'), occurred_at=primero.occurred_at + timedelta(seconds=1))
    try:
        await store.guardar_eventos([primero])
        assert await store.reclamar() == primero
        await store.preparar(primero.key, [])
        await store.guardar_eventos([ref, segundo])
        assert await store.estado(ref.key) == 'done'
        reclamado = await store.reclamar()
        assert reclamado == replace(segundo, referencia_tipo='anuncio', referencia_id='123')
        assert not await store.reclamar()
    finally:
        await store.close()


@pytest.mark.parametrize('desfase_ms', [-10_001, 10_001])
async def test_referral_no_se_vincula_fuera_de_la_tolerancia(desfase_ms):
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    mensaje = evento()
    ref = replace(evento('ref'), occurred_at=mensaje.occurred_at + timedelta(milliseconds=desfase_ms),
                  solo_atribucion=True, referencia_tipo='anuncio', referencia_id='123')
    try:
        await store.guardar_eventos([mensaje, ref])
        assert await store.reclamar() == mensaje
    finally:
        await store.close()


@pytest.mark.parametrize('transicion', ['procesamiento', 'rechazada', 'incierta', 'interrupcion', 'envio_interrumpido'])
async def test_review_enmascara_el_texto_de_entrada(tmp_path, transicion):
    archivo = tmp_path / 'meta.db'
    store = MetaEventStore(f'sqlite+aiosqlite:///{archivo}')
    entrada = replace(evento(), text='Mi correo es persona@example.org y mi teléfono es 099 123 456')
    try:
        await store.guardar_eventos([entrada])
        assert (await store.reclamar()).text == entrada.text
        if transicion == 'procesamiento':
            await store.marcar(entrada.key, 'review', 'processing_failed')
        elif transicion == 'interrupcion':
            await store.recuperar_interrumpidos()
        else:
            await store.preparar(entrada.key, [{'texto': 'Respuesta pendiente'}])
            assert await store.reservar_parte(entrada.key, 0)
            if transicion == 'envio_interrumpido':
                await store.recuperar_interrumpidos()
            else:
                await store.resultado_parte(entrada.key, 0, transicion)
        with closing(sqlite3.connect(archivo)) as conn:
            assert conn.execute('SELECT status, text FROM meta_inbox').fetchone() == (
                'review', 'Mi correo es (correo) y mi teléfono es (teléfono)',
            )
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


@pytest.mark.parametrize('estado', ['done', 'simulated', 'expired', 'resolved'])
async def test_cuerpos_terminales_se_vacian_al_cerrar_y_al_reabrir(tmp_path, estado):
    archivo = tmp_path / 'meta.db'
    url = f'sqlite+aiosqlite:///{archivo}'
    e = evento()
    store = MetaEventStore(url)
    try:
        await store.guardar_eventos([e])
        assert await store.reclamar() == e
        await store.preparar(e.key, [{'texto': 'Datos personales'}])
        if estado in ('done', 'simulated'):
            await store.reservar_parte(e.key, 0)
            await store.resultado_parte(e.key, 0, 'enviada' if estado == 'done' else 'simulada', 'remote1')
        elif estado == 'expired':
            await store.marcar(e.key, 'expired', 'outside_window')
        else:
            await store.marcar(e.key, 'review', 'processing_failed')
            assert await store.cerrar_revision(e.key)
        partes = await store.partes(e.key)
        assert partes[0]['mensaje'] == {}
        with closing(sqlite3.connect(archivo)) as conn, conn:
            assert conn.execute('SELECT status, text FROM meta_inbox').fetchone() == (estado, '')
            conn.execute('UPDATE meta_inbox SET text = ?', (e.text,))
            conn.execute("UPDATE meta_outbox SET mensaje = '{\"texto\":\"Datos personales\"}'")
    finally:
        await store.close()
    store = MetaEventStore(url)
    try:
        assert await store.estado(e.key) == estado
        assert await store.partes(e.key) == partes
        assert await store.guardar_eventos([e]) == 0
        with closing(sqlite3.connect(archivo)) as conn:
            assert conn.execute('SELECT text FROM meta_inbox').fetchone() == ('',)
    finally:
        await store.close()


async def test_review_conserva_cuerpos_hasta_vencer_el_plazo_si_se_habilita(tmp_path):
    archivo = tmp_path / 'meta.db'
    url = f'sqlite+aiosqlite:///{archivo}'
    ahora = datetime.now(UTC)
    viejo = replace(evento('viejo'), occurred_at=ahora - timedelta(days=8))
    reciente = replace(evento('reciente'), occurred_at=ahora)
    store = MetaEventStore(url)
    try:
        await store.guardar_eventos([viejo, reciente])
        for e in (viejo, reciente):
            assert await store.reclamar() == e
            await store.preparar(e.key, [{'texto': 'Datos personales'}])
            await store.marcar(e.key, 'review', 'send_uncertain')
        assert await store.reclamar(ahora) is None
        assert (await store.partes(viejo.key))[0]['mensaje'] == {'texto': 'Datos personales'}
    finally:
        await store.close()
    store = MetaEventStore(url, retencion_revision=timedelta(days=7))
    try:
        assert await store.estado(viejo.key) == 'review'
        assert (await store.partes(viejo.key))[0]['mensaje'] == {}
        assert (await store.partes(reciente.key))[0]['mensaje'] == {'texto': 'Datos personales'}
        assert await store.reclamar(ahora + timedelta(days=8)) is None
        assert (await store.partes(reciente.key))[0]['mensaje'] == {}
        with closing(sqlite3.connect(archivo)) as conn:
            assert conn.execute('SELECT status, text FROM meta_inbox ORDER BY orden').fetchall() == [
                ('review', ''), ('review', ''),
            ]
    finally:
        await store.close()
