"""Caminos de `container.py` que no recorren los tests de cierre. Sin red."""

import pytest
from helpers import ScriptLLM

from asistente.application.llm_respaldo import LLMConRespaldo
from asistente.application.salud_ia import LLMVigilado, SaludIA
from asistente.config import Settings
from asistente.container import Aplicacion, build_application, build_llm, build_registro, build_store
from asistente.infrastructure.gemini.client import GeminiClient
from asistente.infrastructure.storage.memory import InMemorySessionStore
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.infrastructure.wordpress.consultas import SimuladorRegistroConsultas, WordPressRegistroConsultas


def _settings(**extra) -> Settings:
    return Settings(_env_file=None, gemini_api_key="clave-ficticia", **extra)


def test_build_store_sin_url_usa_memoria():
    assert isinstance(build_store(_settings()), InMemorySessionStore)


async def test_build_store_con_url_usa_sql(tmp_path):
    store = build_store(_settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'x.db'}"))
    try:
        assert isinstance(store, SqlSessionStore)
    finally:
        await store.close()


def test_build_llm_sin_respaldo_devuelve_solo_el_principal():
    assert isinstance(build_llm(_settings(gemini_fallback_model="")), GeminiClient)


def test_build_llm_con_respaldo_conmuta_entre_dos_modelos():
    assert isinstance(build_llm(_settings(gemini_fallback_model="otro")), LLMConRespaldo)


def test_build_llm_con_salud_lo_envuelve_para_vigilarlo():
    assert isinstance(build_llm(_settings(), SaludIA()), LLMVigilado)


def test_build_registro_sin_token_es_simulador():
    assert isinstance(build_registro(_settings(flacso_inquiries_token="")), SimuladorRegistroConsultas)


async def test_build_registro_con_token_es_el_del_sitio():
    registro = build_registro(_settings(flacso_inquiries_token="t" * 32))
    try:
        assert isinstance(registro, WordPressRegistroConsultas)
    finally:
        await registro.close()


class _SoloAclose:
    cierres = 0

    async def aclose(self):
        self.cierres += 1


class _Sincrono:
    cierres = 0

    def close(self):
        self.cierres += 1


class _SinCierre:
    pass


async def test_close_con_recursos_variados_cierra_cada_uno_a_su_manera():
    aclose, sincrono = _SoloAclose(), _Sincrono()
    app = build_application(_settings(), llm=ScriptLLM([]), store=InMemorySessionStore())
    app = Aplicacion(app.agent, app.store, app.modo_prueba, _recursos=(aclose, sincrono, _SinCierre(), None))
    await app.close()
    assert (aclose.cierres, sincrono.cierres) == (1, 1)


async def test_aenter_arranca_y_aexit_cierra():
    store = InMemorySessionStore()
    async with build_application(_settings(), llm=ScriptLLM([]), store=store) as app:
        assert not app._cerrados
    assert app._cerrados


async def test_aenter_cuando_start_falla_cierra_y_propaga():
    app = build_application(_settings(), llm=ScriptLLM([]), store=InMemorySessionStore())
    await app.close()
    with pytest.raises(RuntimeError, match="cerrada"):
        await app.__aenter__()


@pytest.mark.parametrize("encendido", [False, True])
async def test_el_interruptor_conecta_la_redaccion_de_la_ia(encendido):
    app = build_application(_settings(ia_redacta_respuestas=encendido), llm=ScriptLLM())
    try:
        assert (app.agent._redactor is not None) is encendido
    finally:
        await app.close()
