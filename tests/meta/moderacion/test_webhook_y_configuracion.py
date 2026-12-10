"""Webhook de Telegram, arranque y configuración de la moderación."""

import json
from types import SimpleNamespace

import httpx
import pytest

from asistente.config import EDITABLES, Settings, valor_visible
from asistente.infrastructure.meta.comentarios import ComentarioStore
from asistente.infrastructure.telegram.client import secreto_de_webhook
from asistente.interfaces.meta.http import create_app
from asistente.interfaces.meta.moderacion import DecisionesModeracion
from asistente.meta_container import MetaRuntime, build_meta_runtime
from dobles_comentarios import _comentario
from dobles_moderacion import CHAT, TOKEN, Instagram, TelegramFalso


def _app(decisiones):
    async def noop():
        pass

    runtime = SimpleNamespace(despachador=decisiones, start=noop, close=noop, cuentas={})
    return create_app(Settings(_env_file=None), runtime)


class DecisionesFalsas:
    secreto = secreto_de_webhook(TOKEN)

    def __init__(self, falla=False):
        self.recibidas, self.falla = [], falla

    async def desde_telegram(self, actualizacion):
        if self.falla:
            raise RuntimeError("boom")
        self.recibidas.append(actualizacion)


async def _post(app, cuerpo, secreto=None):
    cabeceras = {"X-Telegram-Bot-Api-Secret-Token": secreto} if secreto is not None else {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://prueba") as http:
        return await http.post("/telegram/webhook", content=cuerpo, headers=cabeceras)


async def test_el_webhook_exige_el_secreto_de_telegram():
    decisiones = DecisionesFalsas()
    app = _app(decisiones)
    cuerpo = json.dumps({"callback_query": {"id": "1"}}).encode()
    assert (await _post(app, cuerpo)).status_code == 403
    assert (await _post(app, cuerpo, "incorrecto")).status_code == 403
    assert decisiones.recibidas == []
    ok = await _post(app, cuerpo, secreto_de_webhook(TOKEN))
    assert ok.status_code == 200 and ok.json() == {"ok": True} and decisiones.recibidas == [{"callback_query": {"id": "1"}}]


async def test_el_webhook_responde_200_aunque_falle_el_procesamiento_para_que_telegram_no_reintente():
    app = _app(DecisionesFalsas(falla=True))
    assert (await _post(app, b"{}", secreto_de_webhook(TOKEN))).status_code == 200
    assert (await _post(app, b"no es json", secreto_de_webhook(TOKEN))).status_code == 200
    assert (await _post(app, b"x" * 70000, secreto_de_webhook(TOKEN))).status_code == 413


async def test_sin_moderacion_el_webhook_no_existe():
    async def noop():
        pass

    for runtime in (None, SimpleNamespace(despachador=None, start=noop, close=noop, cuentas={})):
        app = create_app(Settings(_env_file=None), runtime)
        assert (await _post(app, b"{}", "cualquiera")).status_code == 404


async def test_al_arrancar_se_registra_el_webhook_en_telegram():
    async def noop():
        pass

    telegram = TelegramFalso()
    decisiones = DecisionesModeracion(None, None, None, telegram)
    almacen = SimpleNamespace(inicializar=noop, recuperar_interrumpidos=noop)
    aplicacion = SimpleNamespace(start=noop)
    consumidor = SimpleNamespace(iniciar=lambda: None)
    runtime = MetaRuntime(aplicacion, almacen, {}, {}, consumidor, despachador=decisiones,
                          webhook_telegram="https://ia.ejemplo.uy/telegram/webhook")
    await runtime.start()
    assert telegram.webhooks == ["https://ia.ejemplo.uy/telegram/webhook"]


def _config(**cambios):
    base = dict(_env_file=None, meta_comentarios_enabled=True, meta_moderacion_enabled=True,
                meta_instagram_enabled=True, meta_instagram_access_token="ig-token", gemini_api_key="k",
                telegram_bot_token=TOKEN, telegram_chat_id=CHAT, public_base_url="https://ia.ejemplo.uy")
    return Settings(**{**base, **cambios})


def test_moderar_exige_comentarios_telegram_y_direccion_publica():
    assert _config().problemas_moderacion() == []
    assert any("Telegram" in p for p in _config(telegram_bot_token="").problemas_moderacion())
    assert any("Telegram" in p for p in _config(telegram_chat_id="  ").problemas_moderacion())
    assert any("comentarios" in p for p in _config(meta_comentarios_enabled=False).problemas_moderacion())
    assert _config(gemini_api_key="").problemas_moderacion() == []  # la IA es opcional: las reglas moderan igual
    assert any("Instagram" in p for p in _config(meta_instagram_enabled=False).problemas_moderacion())
    assert any("Instagram" in p for p in _config(meta_instagram_access_token="").problemas_moderacion())
    assert any("https" in p for p in _config(public_base_url="").problemas_moderacion())
    assert any("https" in p for p in _config(public_base_url="http://ia.ejemplo.uy").problemas_moderacion())
    assert _config(meta_moderacion_enabled=False, telegram_bot_token="", public_base_url="").problemas_moderacion() == []


def test_no_arranca_moderando_sin_telegram_y_el_motivo_no_incluye_valores():
    with pytest.raises(ValueError) as error:
        build_meta_runtime(_config(telegram_bot_token=""))
    assert "Telegram" in str(error.value) and TOKEN not in str(error.value)


@pytest.mark.parametrize("valor", ["@operador", "-100", "1,,2"])
def test_los_ids_de_operadores_invalidos_se_rechazan_al_arrancar_y_al_editar(valor):
    from pydantic import ValidationError

    from asistente.config import con_ajustes

    with pytest.raises(ValidationError, match="IDs positivos"):
        _config(telegram_usuarios_autorizados=valor)
    with pytest.raises(ValidationError, match="IDs positivos"):
        con_ajustes(_config(), {"telegram_usuarios_autorizados": valor})


def test_lo_necesario_es_editable_desde_el_panel_y_los_secretos_no_se_muestran():
    assert EDITABLES["telegram_bot_token"].tipo == "secreto"
    for variable in ("telegram_chat_id", "telegram_usuarios_autorizados"):
        assert EDITABLES[variable].grupo == "Telegram"
    assert EDITABLES["public_base_url"].grupo == "Servidor"
    assert EDITABLES["meta_moderacion_enabled"].grupo == "Instagram"
    assert "meta_moderacion_ocultar" not in EDITABLES  # la decisión es siempre humana
    assert valor_visible(_config(), "telegram_bot_token") == "configurada"


@pytest.mark.parametrize("respuesta,ok,motivo", [((True, ""), True, ""), ((False, "http_401:401"), False, "http_401:401")])
async def test_arrancar_guarda_si_el_webhook_de_telegram_quedo_registrado_y_por_que_no(respuesta, ok, motivo):
    async def noop():
        pass

    decisiones = DecisionesModeracion(None, None, None, TelegramFalso(webhook=respuesta))
    runtime = MetaRuntime(SimpleNamespace(start=noop), SimpleNamespace(inicializar=noop, recuperar_interrumpidos=noop),
                          {}, {}, SimpleNamespace(iniciar=lambda: None), despachador=decisiones,
                          webhook_telegram="https://ia.ejemplo.uy/telegram/webhook")
    assert runtime.webhook_telegram_ok is None  # todavía no se intentó
    await runtime.start()
    assert (runtime.webhook_telegram_ok, runtime.webhook_telegram_motivo) == (ok, motivo)


async def test_ultimo_recibido_devuelve_none_sin_comentarios_y_la_fecha_mas_reciente_con_zona(tmp_path):
    from datetime import UTC, datetime, timedelta

    store = ComentarioStore(f"sqlite+aiosqlite:///{tmp_path / 'u.db'}")
    try:
        assert await store.ultimo_recibido() is None
        await store.guardar([_comentario("c1", "x", edad=timedelta(hours=3)), _comentario("c2", "x", edad=timedelta(hours=1))])
        ultimo = await store.ultimo_recibido()
        assert ultimo.tzinfo is not None and datetime.now(UTC) - ultimo < timedelta(hours=2)
    finally:
        await store.close()


@pytest.mark.parametrize(("valor", "esperado"), [("act_123", "act_123"), (" 123 ", "act_123"), ("", "")])
def test_la_cuenta_publicitaria_se_normaliza_con_act(valor, esperado):
    assert _config(meta_ads_account_id=valor).meta_ads_account_id == esperado


@pytest.mark.parametrize("valor", ["act_", "act_12a", "https://business.facebook.com"])
def test_una_cuenta_publicitaria_invalida_se_rechaza(valor):
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="cuenta publicitaria"):
        _config(meta_ads_account_id=valor)
