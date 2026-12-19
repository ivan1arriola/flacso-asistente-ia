"""Telegram para publicaciones: botones de enlace, despachador de pulsaciones y comandos, y el webhook."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from asistente import meta_container
from asistente.config import Settings
from asistente.infrastructure.telegram.client import TelegramClient
from asistente.interfaces.meta.http import create_app
from asistente.interfaces.meta.moderacion import texto_no_autorizado
from asistente.interfaces.meta.telegram import DespachadorTelegram
from dobles_publicaciones import CHAT, MAESTRIA, TOKEN, InstagramFalso, TelegramFalso, armar_servicio, cerrar, publicacion


def _pulsacion(dato, chat=CHAT, usuario=None):
    return {"callback_query": {"id": "cb1", "from": usuario or {"id": 42, "username": "ana"}, "data": dato,
                               "message": {"message_id": 1001, "chat": {"id": int(chat)}}}}


def _mensaje(texto, chat=CHAT, usuario=None):
    return {"message": {"text": texto, "chat": {"id": int(chat)}, "from": usuario or {"id": 42, "username": "ana"}}}


class DecisionesFalsas:
    def __init__(self):
        self.recibidas = []

    async def desde_telegram(self, actualizacion):
        self.recibidas.append(actualizacion)


@pytest.fixture
async def mundo(tmp_path):
    e = armar_servicio(tmp_path, instagram=InstagramFalso([publicacion(111, MAESTRIA)]))
    e.decisiones = DecisionesFalsas()
    e.despachador = DespachadorTelegram(e.telegram, frozenset({"42", "7"}), e.decisiones, e.servicio)
    yield e
    await cerrar(e)


# --- Cliente: botones de enlace ----------------------------------------------------------------------


async def test_los_botones_https_se_envian_como_enlaces_y_el_resto_como_callback_data():
    pedidos = []

    def manejador(request):
        pedidos.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 5}})

    telegram = TelegramClient(TOKEN, CHAT, httpx.AsyncClient(transport=httpx.MockTransport(manejador)))
    await telegram.enviar_con_botones("hola", [[("✅ Confirmar", "p:c:1"), ("✏️ Editar", "https://ia.flacso.edu.uy/editar/1")]])
    assert pedidos[0]["reply_markup"]["inline_keyboard"] == [[
        {"text": "✅ Confirmar", "callback_data": "p:c:1"},
        {"text": "✏️ Editar", "url": "https://ia.flacso.edu.uy/editar/1"},
    ]]


# --- Despachador: pulsaciones ------------------------------------------------------------------------


async def test_una_pulsacion_con_prefijo_m_va_a_la_moderacion(mundo):
    await mundo.despachador.desde_telegram(_pulsacion("m:h:c1"))
    assert len(mundo.decisiones.recibidas) == 1 and mundo.telegram.respuestas == []


async def test_una_pulsacion_p_c_confirma_la_sugerencia_y_responde_a_quien_pulso(mundo):
    await mundo.servicio.buscar_nuevas()
    await mundo.despachador.desde_telegram(_pulsacion("p:c:111:1"))
    assert (await mundo.store.obtener("111"))["estado"] == "etiquetada"
    assert mundo.telegram.respuestas == [("cb1", "Vinculada.")]
    assert "Vinculada por telegram:42" in mundo.telegram.ediciones[0][1] and mundo.telegram.ediciones[0][0] == 1001


async def test_una_pulsacion_p_n_marca_sin_vinculo(mundo):
    await mundo.servicio.buscar_nuevas()
    await mundo.despachador.desde_telegram(_pulsacion("p:n:111:1", usuario={"first_name": "Beto", "id": 7}))
    assert (await mundo.store.obtener("111"))["actualizado_por"] == "telegram:7"
    assert mundo.telegram.respuestas == [("cb1", "Marcada sin vínculo.")]


async def test_una_pulsacion_repetida_responde_que_ya_fue_resuelta(mundo):
    await mundo.servicio.buscar_nuevas()
    await mundo.despachador.desde_telegram(_pulsacion("p:c:111:1"))
    await mundo.despachador.desde_telegram(_pulsacion("p:c:111:1"))
    assert "ya fue resuelta" in mundo.telegram.respuestas[-1][1]


@pytest.mark.parametrize("dato", ["p:x:111", "p:c:abc", "p:c", "desconocido:1", ""])
async def test_una_pulsacion_con_datos_invalidos_o_prefijo_desconocido_solo_apaga_el_cargando(mundo, dato):
    await mundo.despachador.desde_telegram(_pulsacion(dato))
    assert mundo.telegram.respuestas == [("cb1", "")] and mundo.decisiones.recibidas == []


async def test_una_pulsacion_de_publicaciones_sin_el_servicio_activo_solo_apaga_el_cargando(mundo):
    sin_servicio = DespachadorTelegram(mundo.telegram, frozenset({"42"}), mundo.decisiones, None)
    await sin_servicio.desde_telegram(_pulsacion("p:c:111:1"))
    assert mundo.telegram.respuestas == [("cb1", "")]


async def test_una_pulsacion_de_moderacion_sin_moderacion_activa_solo_apaga_el_cargando(mundo):
    solo_publicaciones = DespachadorTelegram(mundo.telegram, frozenset({"42"}), None, mundo.servicio)
    await solo_publicaciones.desde_telegram(_pulsacion("m:h:c1"))
    assert mundo.telegram.respuestas == [("cb1", "")]


async def test_una_pulsacion_de_otro_chat_se_ignora_sin_responder(mundo):
    await mundo.despachador.desde_telegram(_pulsacion("p:c:111:1", chat="-999"))
    assert mundo.telegram.respuestas == [] and mundo.decisiones.recibidas == []


@pytest.mark.parametrize("dato", ["p:c:111:1", "p:n:111:1", "m:h:c1"])
@pytest.mark.parametrize("autorizados", [frozenset(), frozenset({"7"})])
async def test_una_pulsacion_de_un_usuario_no_autorizado_responde_no_autorizado(mundo, dato, autorizados):
    d = DespachadorTelegram(mundo.telegram, autorizados, mundo.decisiones, mundo.servicio)
    await d.desde_telegram(_pulsacion(dato))
    assert mundo.telegram.respuestas == [("cb1", texto_no_autorizado("42"))] and mundo.telegram.alertas == [True]
    assert mundo.decisiones.recibidas == [] and (await mundo.store.obtener("111")) is None


async def test_una_pulsacion_de_un_usuario_autorizado_se_procesa(mundo):
    d = DespachadorTelegram(mundo.telegram, frozenset({"42"}), mundo.decisiones, mundo.servicio)
    await d.desde_telegram(_pulsacion("m:h:c1"))
    assert len(mundo.decisiones.recibidas) == 1


async def test_una_actualizacion_que_no_es_pulsacion_ni_mensaje_se_ignora(mundo):
    await mundo.despachador.desde_telegram({"edited_message": {}})
    assert mundo.telegram.textos == [] and mundo.telegram.respuestas == []


# --- Despachador: comandos ---------------------------------------------------------------------------


@pytest.mark.parametrize("comando", ["/publicaciones", "/publicaciones@flacso_bot", "/publicaciones ahora"])
async def test_el_comando_publicaciones_responde_al_instante_y_busca_en_segundo_plano(mundo, comando):
    await mundo.despachador.desde_telegram(_mensaje(comando))
    assert mundo.telegram.textos == ["Buscando publicaciones nuevas…"]
    await asyncio.gather(*mundo.servicio._tareas)
    assert mundo.telegram.textos[-1] == "Listo: 1 publicación(es) nueva(s) para vincular."
    assert len(mundo.telegram.mensajes) == 1


async def test_el_comando_cuando_graph_falla_cuenta_que_no_pudo_leer_las_publicaciones(mundo):
    mundo.instagram.error = "http_401:190"
    await mundo.despachador.desde_telegram(_mensaje("/publicaciones"))
    await asyncio.gather(*mundo.servicio._tareas)
    assert mundo.telegram.textos[-1] == "No pude leer las publicaciones de Instagram (http_401:190)."


async def test_el_comando_si_la_busqueda_lanza_avisa_el_error(mundo):
    async def rota():
        raise RuntimeError("boom")

    mundo.servicio.buscar_nuevas = rota
    await mundo.despachador.desde_telegram(_mensaje("/publicaciones"))
    await asyncio.gather(*mundo.servicio._tareas)
    assert mundo.telegram.textos[-1] == "No pude leer las publicaciones de Instagram (error)."


async def test_el_comando_con_una_busqueda_en_curso_responde_que_ya_hay_una(mundo):
    async with mundo.servicio._en_curso:
        await mundo.despachador.desde_telegram(_mensaje("/publicaciones"))
    assert mundo.telegram.textos == ["Ya hay una búsqueda de publicaciones en curso."]
    assert mundo.instagram.pedidos == 0


@pytest.mark.parametrize("autorizados", [frozenset(), frozenset({"7"})])
async def test_el_comando_de_un_usuario_no_autorizado_responde_no_autorizado(mundo, autorizados):
    d = DespachadorTelegram(mundo.telegram, autorizados, mundo.decisiones, mundo.servicio)
    await d.desde_telegram(_mensaje("/publicaciones"))
    assert mundo.telegram.textos == [texto_no_autorizado("42")] and mundo.instagram.pedidos == 0


async def test_el_comando_enviado_en_nombre_de_un_chat_no_se_autoriza(mundo):
    actualizacion = _mensaje("/publicaciones")
    actualizacion["message"]["sender_chat"] = {"id": int(CHAT)}
    await mundo.despachador.desde_telegram(actualizacion)
    assert mundo.telegram.textos == ["No autorizado."] and mundo.instagram.pedidos == 0


async def test_el_comando_desde_otro_chat_se_ignora(mundo):
    await mundo.despachador.desde_telegram(_mensaje("/publicaciones", chat="-999"))
    assert mundo.telegram.textos == []


@pytest.mark.parametrize("texto", ["hola", "", "/otra", "/publicacionesx"])
async def test_un_mensaje_que_no_es_el_comando_se_ignora(mundo, texto):
    await mundo.despachador.desde_telegram(_mensaje(texto))
    assert mundo.telegram.textos == []


async def test_el_comando_sin_publicaciones_activas_se_ignora(mundo):
    d = DespachadorTelegram(mundo.telegram, frozenset({"42"}), mundo.decisiones, None)
    await d.desde_telegram(_mensaje("/publicaciones"))
    assert mundo.telegram.textos == []


# --- Despachador: webhook ----------------------------------------------------------------------------


async def test_registrar_webhook_delega_en_telegram_y_devuelve_el_resultado(mundo):
    assert await mundo.despachador.registrar_webhook("https://ia.flacso.edu.uy/telegram/webhook") == (True, "")
    assert mundo.telegram.webhooks == ["https://ia.flacso.edu.uy/telegram/webhook"]


async def test_registrar_webhook_cuando_telegram_lo_rechaza_devuelve_el_motivo(mundo):
    async def rechaza(url):
        return False, "http_401:401"

    mundo.telegram.registrar_webhook = rechaza
    assert await mundo.despachador.registrar_webhook("https://x/telegram/webhook") == (False, "http_401:401")


def test_el_secreto_del_despachador_es_el_de_telegram(mundo):
    assert mundo.despachador.secreto == mundo.telegram.secreto


# --- Con la moderación apagada y las publicaciones activas (B-10) ------------------------------------


async def test_con_moderacion_apagada_y_publicaciones_activas_el_webhook_se_registra_y_responde(tmp_path, monkeypatch):
    url = f"sqlite+aiosqlite:///{tmp_path / 'w.db'}"
    registrados = []

    async def noop():
        pass

    async def registrar(self, destino):
        registrados.append(destino)
        return True, ""

    async def comandos(self, _):
        return True, ""

    monkeypatch.setattr(TelegramClient, "registrar_webhook", registrar)
    monkeypatch.setattr(TelegramClient, "registrar_comandos", comandos)
    monkeypatch.setattr(meta_container, "build_application", lambda _: SimpleNamespace(
        agent=None, start=noop, close=noop, store=None, api=None))
    settings = Settings(
        _env_file=None, database_url=url, gemini_api_key="k", meta_instagram_enabled=True,
        meta_graph_api_version="v26.0", meta_instagram_account_id="17841400000000000",
        meta_instagram_app_secret="s", meta_verify_token="v", meta_instagram_access_token="ig",
        meta_publicaciones_enabled=True, meta_moderacion_enabled=False, telegram_bot_token=TOKEN,
        telegram_chat_id=CHAT, public_base_url="https://ia.flacso.edu.uy",
    )
    runtime = meta_container.build_meta_runtime(settings)
    assert runtime.decisiones is None and runtime.publicaciones is not None
    runtime.consumidor.iniciar = lambda: None
    app = create_app(settings, runtime)
    try:
        await runtime.start()
        assert registrados == ["https://ia.flacso.edu.uy/telegram/webhook"] and runtime.webhook_telegram_ok is True
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://prueba") as http:
            r = await http.post("/telegram/webhook", content=json.dumps(_mensaje("hola")).encode(),
                                headers={"X-Telegram-Bot-Api-Secret-Token": runtime.despachador.secreto})
        assert r.status_code == 200 and r.json() == {"ok": True}
    finally:
        await runtime.close()


def test_vincular_publicaciones_exige_instagram_telegram_y_direccion_publica():
    base = dict(_env_file=None, meta_publicaciones_enabled=True, meta_instagram_enabled=True,
                meta_instagram_access_token="ig", telegram_bot_token=TOKEN, telegram_chat_id=CHAT,
                public_base_url="https://ia.flacso.edu.uy")
    assert Settings(**base).problemas_publicaciones() == []
    assert any("Instagram" in p for p in Settings(**{**base, "meta_instagram_access_token": ""}).problemas_publicaciones())
    assert any("Telegram" in p for p in Settings(**{**base, "telegram_chat_id": " "}).problemas_publicaciones())
    assert any("https" in p for p in Settings(**{**base, "public_base_url": "http://x"}).problemas_publicaciones())
    assert Settings(**{**base, "meta_publicaciones_enabled": False, "telegram_chat_id": ""}).problemas_publicaciones() == []


def test_no_arranca_vinculando_publicaciones_sin_telegram():
    with pytest.raises(ValueError, match="Telegram"):
        meta_container.build_meta_runtime(Settings(
            _env_file=None, meta_publicaciones_enabled=True, meta_instagram_enabled=True,
            meta_instagram_access_token="ig", public_base_url="https://x"))


@pytest.mark.parametrize("dato", ["prueba:ocultar", "prueba:eliminar", "prueba:falsa"])
async def test_boton_de_prueba_cuando_llega_por_el_webhook_responde_que_se_recibio(mundo, dato):
    app = create_app(Settings(_env_file=None), SimpleNamespace(despachador=mundo.despachador))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://prueba") as http:
        r = await http.post("/telegram/webhook", content=json.dumps(_pulsacion(dato)).encode(),
                            headers={"X-Telegram-Bot-Api-Secret-Token": mundo.despachador.secreto})
    assert r.status_code == 200
    assert mundo.telegram.respuestas == [("cb1", "Botón de prueba recibido correctamente.")]
    assert mundo.decisiones.recibidas == []


async def test_una_pulsacion_con_el_formato_viejo_sin_intento_se_rechaza_y_lo_dice(mundo):
    await mundo.servicio.buscar_nuevas()
    await mundo.despachador.desde_telegram(_pulsacion("p:c:111"))
    assert mundo.telegram.respuestas == [("cb1", "Ese aviso fue reemplazado por uno más nuevo.")]
    assert (await mundo.store.obtener("111"))["estado"] == "preguntada"


async def test_una_pulsacion_con_intento_no_numerico_solo_apaga_el_cargando(mundo):
    await mundo.despachador.desde_telegram(_pulsacion("p:c:111:x"))
    assert mundo.telegram.respuestas == [("cb1", "")]
