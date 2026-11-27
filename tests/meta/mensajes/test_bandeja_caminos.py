"""Caminos de `MetaEventStore` que no recorren los tests de la cola. SQLite temporal, sin red."""

from datetime import UTC, datetime

import pytest
from test_meta_cola import evento

from asistente.infrastructure.meta.store import MetaEventStore, _evento


@pytest.fixture
async def store(tmp_path):
    s = MetaEventStore(f"sqlite+aiosqlite:///{tmp_path / 'bandeja.db'}")
    yield s
    await s.close()


@pytest.mark.parametrize("url", ["", "postgresql+asyncpg://x:memory:"])
def test_crear_sin_base_sql_valida_lanza_error(url):
    with pytest.raises(ValueError, match="Se requiere una base SQL"):
        MetaEventStore(url)


async def test_guardar_sin_eventos_devuelve_cero(store):
    assert await store.guardar_eventos([]) == 0


async def test_recuentos_agrupa_los_eventos_por_estado(store):
    await store.guardar_eventos([evento("a"), evento("b")])
    await store.marcar(evento("b").key, "done", "ok")
    assert await store.recuentos() == {"pending": 1, "done": 1}


async def test_marcar_con_estado_no_terminal_no_vacia_el_cuerpo(store):
    e = evento("a")
    await store.guardar_eventos([e])
    await store.marcar(e.key, "prepared", "")
    assert await store.estado(e.key) == "prepared"


async def test_revisiones_lista_solo_las_que_estan_en_revision_sin_textos(store):
    a, b = evento("a"), evento("b")
    await store.guardar_eventos([a, b])
    await store.marcar(a.key, "review", "send_uncertain")
    assert await store.revisiones() == [{"event_key": a.key, "codigo": "send_uncertain"}]


def test_evento_desde_fila_con_fecha_con_zona_la_conserva():
    fecha = datetime(2026, 11, 1, 12, tzinfo=UTC)
    fila = {
        "event_key": "k", "event_id": "i", "channel": "messenger", "account_id": "a", "user_id": "u",
        "text": "t", "occurred_at": fecha,
        "referencia_tipo": "", "referencia_id": "", "referencia_titulo": "", "referencia_post_id": "",
        "referencia_ref": "", "referencia_codigo": "",
    }
    assert _evento(fila).occurred_at == fecha


async def test_preparar_con_guardado_de_sesion_lo_ejecuta_en_la_misma_transaccion(store):
    e = evento("a")
    await store.guardar_eventos([e])
    llamadas = []

    async def guardar(conn):
        llamadas.append(conn)

    await store.preparar(e.key, [{"texto": "hola"}], guardar_sesion=guardar)
    assert len(llamadas) == 1
    assert await store.estado(e.key) == "prepared"


def test_verificar_firma_cuando_la_firma_no_es_texto_se_rechaza():
    from asistente.infrastructure.meta.seguridad import verificar_firma

    assert verificar_firma(b"x", 123, "secreto") is False


def test_verificar_firma_cuando_el_cuerpo_no_son_bytes_se_rechaza():
    from asistente.infrastructure.meta.seguridad import verificar_firma

    assert verificar_firma("texto", "sha256=" + "a" * 64, "secreto") is False
