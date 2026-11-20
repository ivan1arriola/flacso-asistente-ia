"""Ciclo de vida y cierre coordinado de recursos en Aplicacion y CLI."""

import asyncio
import logging
from types import SimpleNamespace

import pytest
from helpers import ScriptLLM

from asistente.application.llm import LLMReply, Message
from asistente.application.llm_respaldo import LLMConRespaldo
from asistente.config import Settings
from asistente.container import build_application
from asistente.interfaces import cli


class _RecursoEspia:
    def __init__(self, nombre: str, registro: list[str], error: Exception | None = None) -> None:
        self.nombre = nombre
        self._registro = registro
        self._error = error
        self.cierres = 0
        self.loop_activo_al_cerrar = False

    async def close(self) -> None:
        self.cierres += 1
        self.loop_activo_al_cerrar = asyncio.get_running_loop().is_running()
        self._registro.append(self.nombre)
        if self._error is not None:
            raise self._error


class _StoreEspia(_RecursoEspia):
    async def load(self, session_key: str):
        from asistente.application.ports import Sesion

        return Sesion()

    async def save(self, session_key: str, sesion) -> None:
        return None


class _LLMEspia(_RecursoEspia):
    async def generate(self, history, system_prompt, tools, forzar_herramienta=None, obligar_herramienta=False):
        return LLMReply(text="ok")


class _RegistroEspia(_RecursoEspia):
    async def registrar(self, consulta):
        from asistente.domain.consulta_informacion import ResultadoRegistro

        return ResultadoRegistro("simulada")


class _ApiEspia(_RecursoEspia):
    async def get_json(self, path: str, params=None):
        return {}


def _settings() -> Settings:
    return Settings(_env_file=None, gemini_api_key="clave-ficticia-de-prueba")


async def test_aplicacion_cierra_todos_los_recursos_una_sola_vez_y_es_idempotente():
    orden: list[str] = []
    principal = _LLMEspia("llm_principal", orden)
    respaldo = _LLMEspia("llm_respaldo", orden)
    llm = LLMConRespaldo(principal, respaldo)
    store = _StoreEspia("store", orden)
    registro = _RegistroEspia("registro", orden)
    api = _ApiEspia("wordpress_api", orden)

    app = build_application(
        _settings(),
        llm=llm,
        store=store,
        registro=registro,
        api=api,  # type: ignore[arg-type]
    )
    await app.close()
    await app.close()  # segunda llamada idempotente

    assert (principal.cierres, respaldo.cierres, api.cierres, registro.cierres, store.cierres) == (
        1, 1, 1, 1, 1,
    )
    assert all(
        r.loop_activo_al_cerrar for r in (principal, respaldo, api, registro, store)
    )


def test_cli_main_cierra_recursos_en_salida_normal(monkeypatch):
    orden: list[str] = []
    llm = _LLMEspia("llm", orden)
    store = _StoreEspia("store", orden)
    registro = _RegistroEspia("registro", orden)
    api = _ApiEspia("api", orden)

    monkeypatch.setattr(cli, "get_settings", _settings)
    monkeypatch.setattr(
        cli,
        "build_application",
        lambda s: build_application(s, llm=llm, store=store, registro=registro, api=api),  # type: ignore[arg-type]
    )

    async def bucle_normal(app, presentador):
        return None

    monkeypatch.setattr(cli, "_loop", bucle_normal)
    monkeypatch.setattr("sys.argv", ["asistente-consola"])

    cli.main()

    assert (llm.cierres, api.cierres, registro.cierres, store.cierres) == (1, 1, 1, 1)
    assert all(r.loop_activo_al_cerrar for r in (llm, api, registro, store))


@pytest.mark.parametrize("interrupcion", [KeyboardInterrupt, EOFError])
def test_cli_main_cierra_recursos_ante_interrupcion(monkeypatch, interrupcion):
    orden: list[str] = []
    llm = _LLMEspia("llm", orden)
    store = _StoreEspia("store", orden)
    registro = _RegistroEspia("registro", orden)
    api = _ApiEspia("api", orden)

    monkeypatch.setattr(cli, "get_settings", _settings)
    monkeypatch.setattr(
        cli,
        "build_application",
        lambda s: build_application(s, llm=llm, store=store, registro=registro, api=api),  # type: ignore[arg-type]
    )

    async def bucle_interrumpido(app, presentador):
        raise interrupcion()

    monkeypatch.setattr(cli, "_loop", bucle_interrumpido)
    monkeypatch.setattr("sys.argv", ["asistente-consola"])

    cli.main()

    assert (llm.cierres, api.cierres, registro.cierres, store.cierres) == (1, 1, 1, 1)


def test_cli_main_cierra_recursos_cuando_el_bucle_falla_con_error(monkeypatch):
    orden: list[str] = []
    llm = _LLMEspia("llm", orden)
    store = _StoreEspia("store", orden)
    registro = _RegistroEspia("registro", orden)
    api = _ApiEspia("api", orden)

    monkeypatch.setattr(cli, "get_settings", _settings)
    monkeypatch.setattr(
        cli,
        "build_application",
        lambda s: build_application(s, llm=llm, store=store, registro=registro, api=api),  # type: ignore[arg-type]
    )

    async def bucle_con_error(app, presentador):
        raise RuntimeError("fallo inesperado")

    monkeypatch.setattr(cli, "_loop", bucle_con_error)
    monkeypatch.setattr("sys.argv", ["asistente-consola"])

    with pytest.raises(RuntimeError, match="fallo inesperado"):
        cli.main()

    assert (llm.cierres, api.cierres, registro.cierres, store.cierres) == (1, 1, 1, 1)


def test_cli_main_cierra_componentes_ficticios_aun_sin_metodo_close_en_app(monkeypatch):
    """Escenario P05: si en una prueba se sustituye build_application por un contenedor simple."""
    orden: list[str] = []
    llm = ScriptLLM()
    store = _StoreEspia("store", orden)

    app_ficticia = SimpleNamespace(
        agent=SimpleNamespace(_selector=SimpleNamespace(_llm=llm), _store=store),
        store=store,
        modo_prueba=True,
    )

    monkeypatch.setattr(cli, "get_settings", _settings)
    monkeypatch.setattr(cli, "build_application", lambda s: app_ficticia)

    async def bucle_vacio(app, presentador):
        return None

    monkeypatch.setattr(cli, "_loop", bucle_vacio)
    monkeypatch.setattr("sys.argv", ["asistente-consola"])

    cli.main()

    assert store.cierres == 1
    assert llm.cerrado == 1


async def test_fallo_al_cerrar_un_recurso_no_impide_cerrar_los_demas_ni_expone_secretos(caplog):
    orden: list[str] = []
    error_con_secreto = RuntimeError(
        "Fallo en https://x.org con Bearer token-secreto-super-largo-12345 y correo lucia@example.org"
    )
    principal = _LLMEspia("principal", orden, error=error_con_secreto)
    respaldo = _LLMEspia("respaldo", orden)
    llm = LLMConRespaldo(principal, respaldo)
    store = _StoreEspia("store", orden, error=error_con_secreto)
    registro = _RegistroEspia("registro", orden)
    api = _ApiEspia("api", orden)

    app = build_application(
        _settings(),
        llm=llm,
        store=store,
        registro=registro,
        api=api,  # type: ignore[arg-type]
    )

    with caplog.at_level(logging.WARNING):
        await app.close()

    assert (principal.cierres, respaldo.cierres, api.cierres, registro.cierres, store.cierres) == (
        1, 1, 1, 1, 1,
    )
    texto_logs = " ".join(r.getMessage() for r in caplog.records)
    assert "token-secreto-super-largo-12345" not in texto_logs
    assert "lucia@example.org" not in texto_logs
    assert "RuntimeError" in texto_logs


def test_cli_con_purga_habilitada_arranca_dentro_del_loop_y_cierra_la_tarea(monkeypatch):
    orden = []
    store = _StoreEspia('store', orden)
    llm = _LLMEspia('llm', orden)
    api = _ApiEspia('api', orden)
    registro = _RegistroEspia('registro', orden)
    app_creada = []
    settings = Settings(_env_file=None, gemini_api_key='ficticia', retention_purge_enabled=True)
    monkeypatch.setattr(cli, 'get_settings', lambda: settings)

    def construir(s):
        app = build_application(s, llm=llm, store=store, registro=registro, api=api)
        app_creada.append(app)
        return app

    async def bucle(app, presentador):
        from asistente.application.retencion import TareaPurgaPeriodica
        tarea = next(r for r in app._recursos if isinstance(r, TareaPurgaPeriodica))
        assert tarea._tarea is not None and not tarea._tarea.done()

    monkeypatch.setattr(cli, 'build_application', construir)
    monkeypatch.setattr(cli, '_loop', bucle)
    monkeypatch.setattr('sys.argv', ['asistente-consola'])
    cli.main()
    assert (llm.cierres, store.cierres, api.cierres, registro.cierres) == (1, 1, 1, 1)
    assert app_creada[0]._recursos[0]._tarea is None


async def test_start_es_idempotente_y_no_reabre_una_aplicacion_cerrada():
    orden = []
    app = build_application(
        Settings(_env_file=None, retention_purge_enabled=True),
        llm=_LLMEspia('llm', orden), store=_StoreEspia('store', orden),
        registro=_RegistroEspia('registro', orden), api=_ApiEspia('api', orden),
    )
    try:
        await app.start()
        tarea = app._recursos[0]._tarea
        await app.start()
        assert app._recursos[0]._tarea is tarea
    finally:
        await app.close()
    with pytest.raises(RuntimeError, match='cerrada'):
        await app.start()
    assert app._recursos[0]._tarea is None


async def test_fallo_en_start_tambien_cierra_la_aplicacion():
    cierres = []

    async def iniciar():
        raise RuntimeError('inicio fallido')

    async def cerrar():
        cierres.append('cerrada')

    app = SimpleNamespace(start=iniciar, close=cerrar)
    with pytest.raises(RuntimeError, match='inicio fallido'):
        await cli._ejecutar(app, None)
    assert cierres == ['cerrada']

