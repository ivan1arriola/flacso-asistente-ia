"""Clientes HTTP de Instagram (ocultar/eliminar) y de Telegram."""

import json
import logging

import httpx
import pytest

from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.models import MetaCuenta
from asistente.infrastructure.telegram.client import TelegramClient, secreto_de_webhook
from dobles_moderacion import CHAT, TOKEN


CUENTA = MetaCuenta("instagram", "17841400000000000", "token-ficticio", "", "", "v25.0")


def _meta(manejador):
    return MetaClient(CUENTA, httpx.AsyncClient(transport=httpx.MockTransport(manejador)))


@pytest.mark.parametrize("ocultar,valor", [(True, "true"), (False, "false")])
async def test_ocultar_cuando_se_pide_llama_hide_en_el_comentario(ocultar, valor):
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return httpx.Response(200, json={"success": True})

    assert (await _meta(manejador).ocultar_comentario("179000001", ocultar)).estado == "enviada"
    [p] = pedidos
    assert p.method == "POST" and p.url.host == "graph.instagram.com" and p.url.path == "/v25.0/179000001"
    assert p.url.params["hide"] == valor and p.headers["authorization"] == "Bearer token-ficticio"


async def test_eliminar_cuando_se_pide_llama_delete_sobre_el_comentario():
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return httpx.Response(200, json={"success": True})

    assert (await _meta(manejador).eliminar_comentario("179000001")).estado == "enviada"
    [p] = pedidos
    assert p.method == "DELETE" and p.url.path == "/v25.0/179000001" and p.headers["authorization"] == "Bearer token-ficticio"


@pytest.mark.parametrize("metodo", ["ocultar_comentario", "eliminar_comentario"])
@pytest.mark.parametrize("respuesta,estado,codigo", [
    (httpx.Response(400, json={"error": {"code": 100}}), "rechazada", "http_400:100"),
    (httpx.Response(403, json={"error": {"code": 10}}), "rechazada", "http_403:10"),
    (httpx.Response(200, json={"success": False}), "incierta", "2xx_sin_success"),
    (httpx.Response(200, content=b"no es json"), "incierta", "2xx_sin_success"),
    (httpx.Response(500), "incierta", "http_500"),
])
async def test_el_resultado_se_clasifica_sin_dar_nada_por_hecho(metodo, respuesta, estado, codigo):
    r = await getattr(_meta(lambda request: respuesta), metodo)("1")
    assert (r.estado, r.codigo) == (estado, codigo)


async def test_el_detalle_para_el_aviso_es_de_mejor_esfuerzo():
    def manejador(request):
        return httpx.Response(200, json={"username": "alguien"}) if request.url.path.endswith("/179000001") else httpx.Response(500)

    assert await _meta(manejador).detalle_comentario("179000001", "P1") == ("alguien", "")


# --- Telegram ---------------------------------------------------------------------------------------


def _telegram(manejador):
    return TelegramClient(TOKEN, f" {CHAT} ", httpx.AsyncClient(transport=httpx.MockTransport(manejador)))


def _ok(resultado=None):
    return httpx.Response(200, json={"ok": True, "result": resultado if resultado is not None else {}})


async def test_envia_el_mensaje_al_chat_sin_vista_previa_y_recorta_al_limite():
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return _ok()

    assert await _telegram(manejador).enviar("x" * 5000) == (True, "")
    [p] = pedidos
    cuerpo = json.loads(p.content)
    assert str(p.url) == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert cuerpo["chat_id"] == CHAT and len(cuerpo["text"]) == 4096 and "parse_mode" not in cuerpo
    assert cuerpo["link_preview_options"] == {"is_disabled": True}


async def test_con_botones_devuelve_el_id_del_mensaje_y_arma_el_teclado():
    pedidos = []

    def manejador(request):
        pedidos.append(json.loads(request.content))
        return _ok({"message_id": 77})

    mensaje_id, motivo = await _telegram(manejador).enviar_con_botones("hola", [[("Uno", "m:h:1"), ("Dos", "m:e:1")], [("Tres", "m:f:1")]])
    assert (mensaje_id, motivo) == (77, "")
    assert pedidos[0]["reply_markup"] == {"inline_keyboard": [
        [{"text": "Uno", "callback_data": "m:h:1"}, {"text": "Dos", "callback_data": "m:e:1"}],
        [{"text": "Tres", "callback_data": "m:f:1"}],
    ]}


async def test_editar_sin_botones_los_quita_y_con_botones_los_cambia():
    pedidos = []

    def manejador(request):
        pedidos.append((request.url.path.rsplit("/", 1)[-1], json.loads(request.content)))
        return _ok()

    telegram = _telegram(manejador)
    assert await telegram.editar(77, "listo") == (True, "")
    assert await telegram.editar(77, "otra vez", [[("Mostrar", "m:m:1")]]) == (True, "")
    assert pedidos[0][0] == "editMessageText" and pedidos[0][1]["message_id"] == 77
    assert pedidos[0][1]["reply_markup"] == {"inline_keyboard": []}
    assert pedidos[1][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "m:m:1"


async def test_responder_la_pulsacion_y_registrar_el_webhook_con_el_secreto():
    pedidos = []

    def manejador(request):
        pedidos.append((request.url.path.rsplit("/", 1)[-1], json.loads(request.content)))
        return _ok()

    telegram = _telegram(manejador)
    await telegram.responder_pulsacion("cb1", "Listo")
    await telegram.registrar_webhook("https://ia.ejemplo.uy/telegram/webhook")
    assert pedidos[0] == ("answerCallbackQuery", {"callback_query_id": "cb1", "text": "Listo", "show_alert": False})
    metodo, cuerpo = pedidos[1]
    assert metodo == "setWebhook" and cuerpo["url"] == "https://ia.ejemplo.uy/telegram/webhook"
    assert cuerpo["allowed_updates"] == ["callback_query", "message"] and cuerpo["secret_token"] == secreto_de_webhook(TOKEN)


def test_el_secreto_del_webhook_depende_del_token_y_no_lo_revela():
    assert secreto_de_webhook(TOKEN) == secreto_de_webhook(TOKEN) != secreto_de_webhook(TOKEN + "x")
    assert TOKEN not in secreto_de_webhook(TOKEN) and len(secreto_de_webhook(TOKEN)) == 64


@pytest.mark.parametrize("respuesta,motivo", [
    (httpx.Response(401, json={"ok": False, "error_code": 401}), "http_401:401"),
    (httpx.Response(400, json={"ok": False, "error_code": 400, "description": "chat not found"}), "http_400:400"),
    (httpx.Response(429, json={"ok": False, "error_code": 429}), "http_429:429"),
    (httpx.Response(200, json={"ok": False}), "respuesta_invalida"),
    (httpx.Response(502), "http_502"),
])
async def test_los_errores_de_telegram_vuelven_como_codigo_corto_sin_el_token(respuesta, motivo):
    telegram = _telegram(lambda request: respuesta)
    assert await telegram.enviar("hola") == (False, motivo)
    assert await telegram.enviar_con_botones("hola", []) == (None, motivo)
    assert TOKEN not in motivo


async def test_un_fallo_de_red_no_lanza_ni_filtra_la_url():
    def manejador(request):
        raise httpx.ConnectError("fallo", request=request)

    assert await _telegram(manejador).enviar("hola") == (False, "error_transporte")


def test_exige_token_y_chat_y_silencia_el_registro_de_urls():
    with pytest.raises(ValueError):
        TelegramClient("", "1")
    with pytest.raises(ValueError):
        TelegramClient(TOKEN, "  ")
    TelegramClient(TOKEN, "1", httpx.AsyncClient())
    assert logging.getLogger("httpx").level >= logging.WARNING  # httpx registraría la URL con el token
