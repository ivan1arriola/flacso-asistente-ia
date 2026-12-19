"""Panel de moderación: lo pendiente y lo resuelto, con las mismas acciones que los botones de Telegram."""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore
from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.comentarios import ComentarioStore
from asistente.infrastructure.meta.models import ResultadoEnvio
from asistente.infrastructure.meta.moderacion import ModeracionStore
from asistente.infrastructure.telegram.client import TelegramClient
from asistente.interfaces.admin_vistas import diagnostico_moderacion
from asistente.interfaces.meta.http import create_app
from dobles_comentarios import _comentario

BASE = "https://prueba"
TOKEN = "123456:ABC-token-secreto"


@pytest.fixture
async def panel(tmp_path, monkeypatch):
    from asistente.interfaces.admin import _fallos

    _fallos.clear()
    llamadas = {"instagram": [], "telegram": [], "ediciones": []}
    resultado = {"estado": "enviada"}

    def _r():
        return ResultadoEnvio(resultado["estado"], codigo="" if resultado["estado"] == "enviada" else "http_400:100")

    async def ocultar(self, comentario_id, ocultar=True):
        llamadas["instagram"].append(("ocultar" if ocultar else "mostrar", comentario_id))
        return _r()

    async def eliminar(self, comentario_id):
        llamadas["instagram"].append(("eliminar", comentario_id))
        return _r()

    async def enviar(self, texto):
        llamadas["telegram"].append(texto)
        return True, ""

    async def editar(self, mensaje_id, texto, botones=None):
        llamadas["ediciones"].append((mensaje_id, texto, botones))
        return True, ""

    monkeypatch.setattr(MetaClient, "ocultar_comentario", ocultar)
    monkeypatch.setattr(MetaClient, "eliminar_comentario", eliminar)
    monkeypatch.setattr(TelegramClient, "enviar", enviar)
    monkeypatch.setattr(TelegramClient, "editar", editar)

    url = f"sqlite+aiosqlite:///{tmp_path / 'panel.db'}"
    users = AdminUsuarioStore(url)
    await users.crear("admin", "clave-admin-suficientemente-larga", "admin")
    await users.crear("editora", "clave-editora-suficientemente-larga", "editor")
    await users.close()

    comentarios, avisos = ComentarioStore(url), ModeracionStore(url)
    await comentarios.guardar([_comentario("c1", "x"), _comentario("c2", "x"), _comentario("c3", "x")])
    for cid in ("c1", "c2", "c3"):
        await comentarios.marcar(cid, "moderation", "pending")
    await avisos.crear("c1", "P1", "Sos un inútil <script>alert(1)</script>", "insulto", "Insulta a alguien.", "⚠️ aviso c1")
    await avisos.fijar_mensaje("c1", 501)
    await avisos.crear("c2", "P1", "Comentario dos", "spam", "", "⚠️ aviso c2")
    await avisos.fijar_mensaje("c2", 502)
    await avisos.transicion("c2", "pendiente", "oculto", "ana")
    await avisos.crear("c3", "P2", "Comentario tres", "odio", "", "⚠️ aviso c3")
    await avisos.transicion("c3", "pendiente", "eliminado", "beto")
    await comentarios.close()
    await avisos.close()

    def crear(**cambios):
        base = dict(_env_file=None, admin_token="t" * 40, database_url=url, meta_instagram_account_id="17841400000000000",
                    meta_instagram_access_token="token-ficticio", meta_graph_api_version="v25.0",
                    telegram_bot_token=TOKEN, telegram_chat_id="-100123", meta_moderacion_enabled=True, meta_send_enabled=True,
                    public_base_url="https://ia.ejemplo.uy")
        app = create_app(Settings(**{**base, **cambios}), None)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)

    yield crear, url, llamadas, resultado


async def entrar(http, usuario="admin", clave="clave-admin-suficientemente-larga", ruta="/admin/moderacion"):
    assert (await http.post("/admin/entrar", data={"usuario": usuario, "clave": clave})).status_code == 303
    pagina = await http.get(ruta)
    encontrado = re.search(r'name="csrf" value="([^"]+)"', pagina.text)
    return (encontrado.group(1) if encontrado else ""), pagina


async def estado_de(url, comentario_id):
    store = ModeracionStore(url)
    try:
        return (await store.obtener(comentario_id))["estado"]
    finally:
        await store.close()


def _mensaje(respuesta, clave):
    return parse_qs(urlparse(respuesta.headers["location"]).query).get(clave, [""])[0]


async def test_la_pantalla_lista_lo_pendiente_y_lo_resuelto_con_las_acciones_de_cada_estado(panel):
    crear, _, _, _ = panel
    async with crear() as http:
        _, pagina = await entrar(http)
        html = pagina.text
        assert pagina.status_code == 200 and "&lt;script&gt;" in html and "<script>alert" not in html
        assert "Esperando decisión" in html and "Oculto" in html and "Eliminado" in html
        assert "Insulta a alguien." in html and "Spam o posible estafa" in html
        assert 'value="ocultar"' in html and 'value="eliminar"' in html and 'value="falsa_alarma"' in html  # c1
        assert html.count('value="mostrar"') == 1  # solo el oculto (c2)
        assert "por beto" in html  # quién decidió
        assert "El sistema nunca actúa por su cuenta" in html and 'href="/admin/moderacion"' in html


async def test_eliminar_en_el_panel_exige_el_casillero_de_confirmacion(panel):
    crear, _, _, _ = panel
    async with crear() as http:
        _, pagina = await entrar(http)
        assert 'name="confirmar" value="si" required' in pagina.text  # sin marcarlo el navegador no envía


async def test_ocultar_desde_el_panel_oculta_registra_quien_y_actualiza_el_mensaje_de_telegram(panel):
    crear, url, llamadas, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c1", "accion": "ocultar"})
        assert r.status_code == 303 and _mensaje(r, "aviso") == "Comentario oculto."
    assert llamadas["instagram"] == [("ocultar", "c1")]
    assert await estado_de(url, "c1") == "oculto"
    mensaje_id, texto, botones = llamadas["ediciones"][-1]
    assert mensaje_id == 501 and "Ocultado por panel:admin" in texto and botones == [[("👁 Mostrar de nuevo", "m:m:c1")]]


async def test_eliminar_solo_con_confirmacion(panel):
    crear, url, llamadas, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http)
        sin = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c1", "accion": "eliminar"})
        assert "confirmar" in _mensaje(sin, "error") and llamadas["instagram"] == []
        assert await estado_de(url, "c1") == "pendiente"
        con = await http.post("/admin/moderacion/accion",
                              data={"csrf": csrf, "comentario_id": "c1", "accion": "eliminar", "confirmar": "si"})
        assert _mensaje(con, "aviso") == "Comentario eliminado."
    assert llamadas["instagram"] == [("eliminar", "c1")] and await estado_de(url, "c1") == "eliminado"


async def test_falsa_alarma_desde_el_panel_devuelve_el_comentario_al_flujo_normal(panel):
    crear, url, llamadas, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c1", "accion": "falsa_alarma"})
        assert "aviso=" in r.headers["location"]
    assert llamadas["instagram"] == [] and await estado_de(url, "c1") == "falsa_alarma"
    comentarios = ComentarioStore(url)
    assert await comentarios.estado("c1") == "pending"  # vuelve a la cola
    await comentarios.close()


async def test_mostrar_de_nuevo_desde_el_panel(panel):
    crear, url, llamadas, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c2", "accion": "mostrar"})
        assert "aviso=" in r.headers["location"]
    assert llamadas["instagram"] == [("mostrar", "c2")] and await estado_de(url, "c2") == "mostrado"


async def test_si_instagram_rechaza_queda_pendiente_y_se_explica(panel):
    crear, url, llamadas, resultado = panel
    resultado["estado"] = "rechazada"
    async with crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c1", "accion": "ocultar"})
        assert "http_400:100" in _mensaje(r, "error") and "Sigue pendiente" in _mensaje(r, "error")
    assert await estado_de(url, "c1") == "pendiente" and llamadas["ediciones"] == []


async def test_acciones_invalidas_o_de_comentarios_inexistentes_no_hacen_nada(panel):
    crear, _, llamadas, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http)
        for datos in ({"accion": "borrar_todo", "comentario_id": "c1"}, {"accion": "ocultar", "comentario_id": ""},
                      {"accion": "ocultar", "comentario_id": "no-existe"}):
            r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, **datos})
            assert "error=" in r.headers["location"]
    assert llamadas["instagram"] == []


async def test_exige_sesion_y_csrf(panel):
    crear, url, llamadas, _ = panel
    async with crear() as http:
        assert (await http.get("/admin/moderacion")).status_code == 303
        assert (await http.post("/admin/moderacion/accion", data={"comentario_id": "c1", "accion": "ocultar"})).status_code == 303
        await entrar(http)
        assert (await http.post("/admin/moderacion/accion", data={"comentario_id": "c1", "accion": "ocultar"})).status_code == 403
    assert llamadas["instagram"] == [] and await estado_de(url, "c1") == "pendiente"


async def test_una_editora_tambien_puede_moderar(panel):
    crear, _, llamadas, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http, "editora", "clave-editora-suficientemente-larga", "/admin/chat")
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c1", "accion": "ocultar"})
        assert "aviso=" in r.headers["location"]
    assert llamadas["instagram"] == [("ocultar", "c1")]


async def test_sin_credenciales_de_instagram_lo_explica(panel):
    crear, _, llamadas, _ = panel
    async with crear(meta_instagram_access_token="") as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c1", "accion": "ocultar"})
        assert "Instagram" in _mensaje(r, "error")
    assert llamadas["instagram"] == []


async def test_la_pantalla_avisa_si_la_moderacion_esta_apagada(panel):
    crear, _, _, _ = panel
    async with crear(meta_moderacion_enabled=False) as http:
        _, pagina = await entrar(http)
        assert "apagada" in pagina.text and "Telegram" in pagina.text


# --- Configuración de Telegram ----------------------------------------------------------------------


async def test_la_configuracion_tiene_el_bloque_de_telegram_y_el_boton_de_prueba(panel):
    crear, _, _, _ = panel
    async with crear() as http:
        _, pagina = await entrar(http, ruta="/admin/configuracion")
        for variable in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_USUARIOS_AUTORIZADOS", "PUBLIC_BASE_URL",
                         "META_MODERACION_ENABLED"):
            assert variable in pagina.text
        assert 'formaction="/admin/configuracion/telegram-prueba"' in pagina.text
        assert TOKEN not in pagina.text  # el secreto nunca se muestra


async def test_el_mensaje_de_prueba_usa_lo_aplicado_y_avisa_el_resultado(panel):
    crear, _, llamadas, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http, ruta="/admin/configuracion")
        r = await http.post("/admin/configuracion/telegram-prueba", data={"csrf": csrf})
        assert r.status_code == 303 and "aviso=Mensaje+de+prueba" in r.headers["location"]
    [mensaje] = llamadas["telegram"]
    assert "Prueba desde el panel" in mensaje and "admin" in mensaje and TOKEN not in mensaje


async def test_la_prueba_de_telegram_sin_configurar_lo_explica_y_solo_la_hace_un_admin(panel):
    crear, _, llamadas, _ = panel
    async with crear(telegram_bot_token="") as http:
        csrf, _ = await entrar(http, ruta="/admin/configuracion")
        r = await http.post("/admin/configuracion/telegram-prueba", data={"csrf": csrf})
        assert "error=" in r.headers["location"] and "Telegram" in r.headers["location"]
    async with crear() as http:
        csrf, _ = await entrar(http, "editora", "clave-editora-suficientemente-larga", "/admin/chat")
        assert (await http.post("/admin/configuracion/telegram-prueba", data={"csrf": csrf})).status_code == 403
    assert llamadas["telegram"] == []


async def test_un_telegram_que_rechaza_se_explica_sin_mostrar_el_token(panel, monkeypatch):
    crear, _, _, _ = panel

    async def rechaza(self, texto):
        return False, "http_400:400"

    monkeypatch.setattr(TelegramClient, "enviar", rechaza)
    async with crear() as http:
        csrf, _ = await entrar(http, ruta="/admin/configuracion")
        r = await http.post("/admin/configuracion/telegram-prueba", data={"csrf": csrf})
        ubicacion = r.headers["location"]
        assert "error=" in ubicacion and "http_400" in ubicacion and TOKEN not in ubicacion

async def test_prueba_botones_desde_panel_envia_simulacion(panel, monkeypatch):
    crear, _, llamadas, _ = panel
    enviados = []
    async def enviar(self, texto, botones):
        enviados.append((texto, botones))
        return 123, ''
    monkeypatch.setattr(TelegramClient, 'enviar_con_botones', enviar)
    async with crear() as http:
        csrf, pagina = await entrar(http, ruta='/admin/configuracion')
        assert '/admin/configuracion/telegram-botones-prueba' in pagina.text
        r = await http.post('/admin/configuracion/telegram-botones-prueba', data={'csrf': csrf})
        assert 'aviso=' in r.headers['location']
    assert 'prueba' in enviados[0][0].lower()
    assert len(enviados[0][1]) > 0
    assert llamadas['instagram'] == []


# --- Aviso fallido, estado real y almacén compartido -----------------------------------------------------------


async def _sembrar_aviso_fallido(url):
    comentarios, avisos = ComentarioStore(url), ModeracionStore(url)
    await comentarios.guardar([_comentario("c4", "x")])
    await comentarios.marcar("c4", "moderation", "alert_failed")
    await avisos.crear("c4", "P1", "Comentario cuatro", "insulto", "", "⚠️ aviso c4")
    await avisos.transicion("c4", "pendiente", "aviso_fallido")
    await comentarios.close()
    await avisos.close()


async def test_la_pantalla_lista_el_aviso_fallido_con_reintentar_y_las_acciones_normales(panel):
    crear, url, _, _ = panel
    await _sembrar_aviso_fallido(url)
    async with crear() as http:
        _, pagina = await entrar(http)
        assert "Aviso no enviado a Telegram" in pagina.text
        assert pagina.text.count('value="reintentar_aviso"') == 1
        assert pagina.text.count('value="falsa_alarma"') == 2  # c1 pendiente y c4 fallido


async def test_reintentar_aviso_desde_el_panel_reenvia_a_telegram_y_vuelve_a_pendiente(panel, monkeypatch):
    crear, url, _, _ = panel
    await _sembrar_aviso_fallido(url)

    async def enviar_con_botones(self, texto, botones):
        return 777, ""

    monkeypatch.setattr(TelegramClient, "enviar_con_botones", enviar_con_botones)
    async with crear(meta_instagram_access_token="") as http:  # reintentar no necesita Instagram
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion",
                            data={"csrf": csrf, "comentario_id": "c4", "accion": "reintentar_aviso"})
        assert _mensaje(r, "aviso") == "Aviso reenviado por Telegram."
    assert await estado_de(url, "c4") == "pendiente"


async def test_reintentar_aviso_desde_el_panel_cuando_telegram_falla_lo_explica(panel, monkeypatch):
    crear, url, _, _ = panel
    await _sembrar_aviso_fallido(url)

    async def enviar_con_botones(self, texto, botones):
        return None, "http_400:400"

    monkeypatch.setattr(TelegramClient, "enviar_con_botones", enviar_con_botones)
    async with crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion",
                            data={"csrf": csrf, "comentario_id": "c4", "accion": "reintentar_aviso"})
        assert "http_400:400" in _mensaje(r, "error")
    assert await estado_de(url, "c4") == "aviso_fallido"


async def test_ocultar_desde_el_panel_un_aviso_fallido_oculta_el_comentario(panel):
    crear, url, llamadas, _ = panel
    await _sembrar_aviso_fallido(url)
    async with crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c4", "accion": "ocultar"})
        assert _mensaje(r, "aviso") == "Comentario oculto."
    assert llamadas["instagram"] == [("ocultar", "c4")] and await estado_de(url, "c4") == "oculto"


async def test_el_panel_reutiliza_el_almacen_de_avisos_del_runtime(panel):
    from types import SimpleNamespace

    _, url, _, _ = panel
    avisos, comentarios = ModeracionStore(url), ComentarioStore(url)
    runtime = SimpleNamespace(avisos_moderacion=avisos, comentarios=comentarios, store=None, decisiones=None,
                              cuentas={}, webhook_telegram_ok=True, webhook_telegram_motivo="")
    app = create_app(Settings(_env_file=None, admin_token="t" * 40, database_url=url, meta_moderacion_enabled=True,
                              meta_instagram_enabled=True, meta_instagram_access_token="tok",
                              telegram_bot_token=TOKEN, telegram_chat_id="-100123"), runtime)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as http:
            _, pagina = await entrar(http)
            assert pagina.status_code == 200 and "Sos un inútil" in pagina.text
            assert getattr(app.state, "admin_moderacion", None) is None  # no creó un segundo almacén
    finally:
        await avisos.close()
        await comentarios.close()


async def test_la_pantalla_muestra_el_estado_real_de_la_moderacion_activa(panel):
    crear, _, _, _ = panel
    async with crear(meta_instagram_enabled=True) as http:
        _, pagina = await entrar(http)
        assert "Estado real: Webhook de Telegram sin registrar" in pagina.text


# --- diagnóstico ----------------------------------------------------------------------------------------------

AHORA = datetime(2026, 11, 20, 12, tzinfo=UTC)


def _cfg(**cambios):
    base = dict(_env_file=None, meta_instagram_enabled=True, meta_instagram_access_token="tok",
                telegram_bot_token=TOKEN, telegram_chat_id="-100123", telegram_usuarios_autorizados="42")
    return Settings(**{**base, **cambios})


@pytest.mark.parametrize("cambios,webhook,ultimo,esperado", [
    (dict(telegram_bot_token=""), True, AHORA, "Telegram sin configurar"),
    (dict(telegram_chat_id=" "), True, AHORA, "Telegram sin configurar"),
    (dict(meta_instagram_access_token=""), True, AHORA, "Sin token de Instagram"),
    (dict(meta_instagram_enabled=False), True, AHORA, "Sin token de Instagram"),
    ({}, False, AHORA, "Webhook de Telegram sin registrar (http_401)"),
    ({}, None, AHORA, "Webhook de Telegram sin registrar (todavía no se intentó)"),
    (dict(telegram_usuarios_autorizados=""), True, AHORA, "No hay usuarios de Telegram autorizados"),
    ({}, True, None, "No llegan comentarios hace 24 h: revisá la suscripción «comments» en la app de Meta."),
    ({}, True, AHORA - timedelta(hours=25), "No llegan comentarios hace 24 h"),
    ({}, True, AHORA - timedelta(hours=23), "activa"),
])
def test_diagnostico_cuando_falta_algo_dice_que_es_y_si_no_falta_nada_dice_activa(cambios, webhook, ultimo, esperado):
    motivo = "http_401" if webhook is False else ""
    assert esperado in diagnostico_moderacion(_cfg(**cambios), webhook, motivo, ultimo, AHORA)


# --- Ensayo: solo acciones reversibles ------------------------------------------------------------------


async def test_panel_ensayo_cuando_se_lista_un_pendiente_no_ofrece_eliminar(panel):
    crear, _, _, _ = panel
    async with crear(meta_send_enabled=False) as http:
        _, pagina = await entrar(http)
    assert 'value="ocultar"' in pagina.text and 'value="falsa_alarma"' in pagina.text
    assert 'value="eliminar"' not in pagina.text and "En modo ensayo no se puede eliminar" in pagina.text


async def test_panel_ensayo_cuando_se_envia_eliminar_se_rechaza_sin_llamar_a_instagram(panel):
    crear, url, llamadas, _ = panel
    async with crear(meta_send_enabled=False) as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion",
                            data={"csrf": csrf, "comentario_id": "c1", "accion": "eliminar", "confirmar": "si"})
    assert _mensaje(r, "error") == "En modo ensayo no se elimina en Instagram."
    assert llamadas["instagram"] == [] and await estado_de(url, "c1") == "pendiente"


async def test_panel_ensayo_cuando_se_oculta_se_ejecuta(panel):
    crear, url, llamadas, _ = panel
    async with crear(meta_send_enabled=False) as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c1", "accion": "ocultar"})
    assert _mensaje(r, "aviso") == "Comentario oculto." and llamadas["instagram"] == [("ocultar", "c1")]
    assert await estado_de(url, "c1") == "oculto"


async def test_moderacion_del_panel_pasa_el_secreto_de_instagram_al_cliente(panel, monkeypatch):
    crear, _, _, _ = panel
    cuentas = []

    async def espia(self, comentario_id, ocultar=True):
        cuentas.append(self.cuenta)
        return ResultadoEnvio("enviada")

    monkeypatch.setattr(MetaClient, "ocultar_comentario", espia)
    async with crear(meta_instagram_app_secret="sec-mod-ig") as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/moderacion/accion", data={"csrf": csrf, "comentario_id": "c1", "accion": "ocultar"})
    assert _mensaje(r, "aviso") == "Comentario oculto."
    assert len(cuentas) == 1 and cuentas[0].app_secret == "sec-mod-ig"
