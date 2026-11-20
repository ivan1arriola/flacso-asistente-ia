"""Caminos de los almacenes de sesión y de configuración que los otros tests no recorren."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from asistente.application.ports import Sesion
from asistente.infrastructure.storage.configuracion import ConfiguracionStore
from asistente.infrastructure.storage.memory import InMemorySessionStore
from asistente.infrastructure.storage.sql import SqlSessionStore

AHORA = datetime(2026, 11, 1, 12, tzinfo=UTC)


async def test_sql_cuando_cargan_a_la_vez_el_esquema_se_crea_una_sola_vez(tmp_path):
    store = SqlSessionStore(f"sqlite+aiosqlite:///{tmp_path / 'a.db'}")
    try:
        resultados = await asyncio.gather(*(store.load(f"k{i}") for i in range(4)))
        assert resultados == [Sesion()] * 4
    finally:
        await store.close()


async def test_memoria_cuando_la_sesion_no_existe_devuelve_vacia():
    assert await InMemorySessionStore().load("nadie") == Sesion()


async def test_memoria_guarda_una_copia_del_historial():
    store = InMemorySessionStore(ahora=lambda: AHORA)
    sesion = Sesion()
    await store.save("k", sesion)
    sesion.history.append("x")
    assert (await store.load("k")).history == []


async def test_memoria_purge_borra_solo_las_inactivas_y_cuenta():
    reloj = [AHORA - timedelta(days=30)]
    store = InMemorySessionStore(ahora=lambda: reloj[0])
    await store.save("vieja", Sesion())
    reloj[0] = AHORA
    await store.save("nueva", Sesion())
    assert await store.purge_older_than(AHORA - timedelta(days=1)) == 1
    assert set(store._sesiones) == {"nueva"}


async def test_memoria_close_no_hace_nada():
    assert await InMemorySessionStore().close() is None


@pytest.fixture
async def config(tmp_path):
    store = ConfiguracionStore(f"sqlite+aiosqlite:///{tmp_path / 'c.db'}")
    yield store
    await store.close()


async def test_configuracion_leer_cuando_esta_vacia_devuelve_vacio(config):
    assert await config.leer() == {}


async def test_configuracion_guardar_reemplaza_valores_y_restaura_otros(config):
    await config.guardar({"A": "1", "B": "2"}, [], "ana")
    await config.guardar({"A": "3"}, ["B"], "beto")
    assert await config.leer() == {"A": "3"}


async def test_configuracion_historial_registra_quien_y_que_pero_no_el_valor(config):
    await config.guardar({"A": "secreto"}, [], "ana")
    await config.guardar({}, ["A"], "beto")
    historial = await config.historial()
    assert [(h["usuario"], h["variable"], h["accion"]) for h in historial] == [
        ("beto", "A", "restaurar"),
        ("ana", "A", "cambio"),
    ]
    assert "secreto" not in str(historial)
    assert len(await config.historial(limite=1)) == 1
