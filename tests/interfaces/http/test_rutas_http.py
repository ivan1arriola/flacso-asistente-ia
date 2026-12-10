"""Rutas HTTP del servicio: raíz, panel, salud, cabeceras y webhook de Meta."""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx

from asistente.application.respuesta import Respuesta
from asistente.config import Settings
from asistente.infrastructure.meta.models import MetaCuenta, ResultadoEnvio
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.meta.http import create_app
from asistente.interfaces.meta.worker import ConsumidorMeta
from asistente.meta_container import MetaRuntime
from dobles_panel import Panel, csrf_de, entrar, fallos_limpios, panel  # noqa: F401

BASE = "https://prueba"


def _cliente(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)


# --- Raíz y /admin -----------------------------------------------------------------------------------


async def test_raiz_cuando_se_pide_redirige_al_panel(panel):
    async with panel.http(panel.app()) as http:
        r = await http.get("/")
    assert r.status_code == 302 and r.headers["location"] == "/admin"


async def test_admin_cuando_hay_sesion_lleva_al_chat_de_prueba(panel):
    async with panel.http(panel.app()) as http:
        await entrar(http)
        r = await http.get("/admin")
        assert r.status_code == 302 and r.headers["location"] == "/admin/chat"
        assert (await http.get("/", follow_redirects=True)).status_code == 200


async def test_las_paginas_retiradas_del_panel_ya_no_existen(panel):
    async with panel.http(panel.app()) as http:
        csrf = await entrar(http)
        for ruta in ("/admin/palabras", "/admin/estado", "/admin/publicaciones", "/admin/publicaciones/1"):
            assert (await http.get(ruta)).status_code == 404, ruta
        assert (await http.post("/admin/palabras/guardar", data={"csrf": csrf})).status_code in (404, 405)
        assert (await http.get("/admin/chat")).status_code == 200


async def test_admin_cuando_no_hay_sesion_termina_en_la_pantalla_de_entrada(panel):
    async with panel.http(panel.app()) as http:
        r = await http.get("/", follow_redirects=True)
    assert r.status_code == 200 and str(r.url).endswith("/admin/entrar") and 'name="usuario"' in r.text


async def test_admin_cuando_el_panel_esta_inactivo_responde_404_aunque_la_raiz_redirija(tmp_path):
    p = Panel(f"sqlite+aiosqlite:///{tmp_path / 'vacio.db'}")
    try:
        async with p.http(p.app(admin_token="")) as http:
            assert (await http.get("/")).status_code == 302
            assert (await http.get("/admin")).status_code == 404
    finally:
        await p.cerrar()


async def test_admin_cuando_no_hay_base_persistente_responde_404():
    app = create_app(Settings(_env_file=None))
    async with _cliente(app) as http:
        assert (await http.get("/admin")).status_code == 404


# --- Salud -------------------------------------------------------------------------------------------


async def test_health_cuando_se_pide_responde_ok():
    async with _cliente(create_app(Settings(_env_file=None))) as http:
        r = await http.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def _runtime(recuentos, activo=True):
    async def contar():
        return recuentos() if callable(recuentos) else recuentos

    async def noop():
        pass

    return SimpleNamespace(start=noop, close=noop, cuentas={}, store=SimpleNamespace(recuentos=contar),
                           consumidor=SimpleNamespace(activo=lambda: activo))


async def test_ready_cuando_no_hay_integracion_responde_503():
    async with _cliente(create_app(Settings(_env_file=None))) as http:
        r = await http.get("/ready")
    assert r.status_code == 503 and r.json()["detail"] == "Integración desactivada."


async def test_ready_cuando_todo_funciona_informa_los_recuentos():
    app = create_app(Settings(_env_file=None), _runtime({"review": 2, "done": 5}))
    async with _cliente(app) as http:
        r = await http.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready", "events": {"review": 2, "done": 5}, "requires_review": True, "ia": "sin_datos"}


async def test_ready_cuando_la_base_no_responde_dice_persistencia_no_disponible():
    def falla():
        raise RuntimeError("base caída")

    async with _cliente(create_app(Settings(_env_file=None), _runtime(falla))) as http:
        r = await http.get("/ready")
    assert r.status_code == 503 and r.json()["detail"] == "Persistencia no disponible."


async def test_ready_cuando_el_consumidor_esta_caido_responde_503():
    async with _cliente(create_app(Settings(_env_file=None), _runtime({}, activo=False))) as http:
        r = await http.get("/ready")
    assert r.status_code == 503 and r.json()["detail"] == "Consumidor no disponible."


# --- Cabeceras ---------------------------------------------------------------------------------------


async def test_cabeceras_cuando_se_pide_una_ruta_del_panel_lleva_csp_y_no_store(panel):
    async with panel.http(panel.app()) as http:
        r = await http.get("/admin/entrar")
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["content-security-policy"] == (
        "default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["referrer-policy"] == "no-referrer"


async def test_cabeceras_cuando_se_pide_un_estatico_lleva_csp_pero_conserva_su_cache(panel):
    async with panel.http(panel.app()) as http:
        r = await http.get("/admin/static/admin.css")
    assert "content-security-policy" in r.headers and r.headers["cache-control"] == "public, max-age=60"


async def test_cabeceras_cuando_se_pide_una_ruta_fuera_del_panel_no_lleva_csp():
    async with _cliente(create_app(Settings(_env_file=None))) as http:
        r = await http.get("/health")
    assert "content-security-policy" not in r.headers


# --- Webhook de Meta ---------------------------------------------------------------------------------


class ChatFicticio:
    def __init__(self):
        self.llamadas = []

    async def responder(self, mensaje, *, preparar):
        self.llamadas.append(mensaje)
        await preparar(Respuesta("Hola desde el chat neutral"), None)


class TransporteFicticio:
    def __init__(self):
        self.enviados = []

    async def enviar(self, usuario, mensaje):
        self.enviados.append((usuario, mensaje))
        return ResultadoEnvio("enviada", "id-ficticio")

    async def close(self):
        pass


async def test_webhook_cuando_la_firma_es_valida_guarda_antes_de_invocar_el_chat():
    store = MetaEventStore("sqlite+aiosqlite:///:memory:")
    chat, cliente = ChatFicticio(), TransporteFicticio()
    cuenta = MetaCuenta("messenger", "123", "token-ficticio", "secreto-ficticio", "verificar-ficticio", "v26.0")
    consumidor = ConsumidorMeta(chat, store, {"messenger": cliente}, enviar=True)
    consumidor.iniciar = lambda: None  # el test ejecuta cada paso a mano

    async def noop():
        pass

    runtime = MetaRuntime(SimpleNamespace(start=noop, close=noop), store, {"messenger": cuenta},
                          {"messenger": cliente}, consumidor)
    app = create_app(Settings(_env_file=None), runtime)
    cuerpo = json.dumps({"object": "page", "entry": [{"id": "123", "messaging": [{
        "sender": {"id": "456"}, "recipient": {"id": "123"},
        "timestamp": int(datetime.now(UTC).timestamp() * 1000),
        "message": {"mid": "mid-ficticio", "text": "hola"}}]}]}).encode()
    firma = "sha256=" + hmac.new(b"secreto-ficticio", cuerpo, hashlib.sha256).hexdigest()
    async with app.router.lifespan_context(app):
        async with _cliente(app) as http:
            assert (await http.get("/meta/messenger/webhook", params={
                "hub.mode": "subscribe", "hub.verify_token": "verificar-ficticio", "hub.challenge": "987"})).text == "987"
            assert (await http.get("/meta/messenger/webhook", params={
                "hub.mode": "subscribe", "hub.verify_token": "otro", "hub.challenge": "987"})).status_code == 403
            assert (await http.post("/meta/messenger/webhook", content=cuerpo)).status_code == 403
            cabeceras = {"X-Hub-Signature-256": firma}
            assert (await http.post("/meta/messenger/webhook", content=cuerpo, headers=cabeceras)).json() == {"accepted": 1}
            assert not chat.llamadas and not cliente.enviados
            assert (await http.post("/meta/messenger/webhook", content=cuerpo, headers=cabeceras)).json() == {"accepted": 0}
            await consumidor.paso()
            await consumidor.paso()
            assert len(chat.llamadas) == len(cliente.enviados) == 1
            assert chat.llamadas[0].conversation_id == "messenger:123:456"


async def test_webhook_cuando_el_servicio_esta_desactivado_responde_404_sin_construir_nada():
    app = create_app(Settings(_env_file=None))
    async with app.router.lifespan_context(app):
        async with _cliente(app) as http:
            assert (await http.post("/meta/instagram/webhook", json={})).status_code == 404


async def test_webhook_cuando_la_integracion_se_apaga_mientras_llega_el_cuerpo_responde_503():
    store = MetaEventStore("sqlite+aiosqlite:///:memory:")
    cuenta = MetaCuenta("messenger", "123", "token-ficticio", "secreto-ficticio", "verificar-ficticio", "v26.0")

    async def noop():
        pass

    runtime = MetaRuntime(SimpleNamespace(start=noop, close=noop), store, {"messenger": cuenta}, {}, None)
    app = create_app(Settings(_env_file=None), runtime)
    cuerpo = json.dumps({"object": "page", "entry": []}).encode()
    firma = "sha256=" + hmac.new(b"secreto-ficticio", cuerpo, hashlib.sha256).hexdigest()

    async def cuerpo_que_apaga():
        yield cuerpo
        app.state.runtime = None

    async with _cliente(app) as http:
        r = await http.post("/meta/messenger/webhook", content=cuerpo_que_apaga(), headers={"X-Hub-Signature-256": firma})
    assert r.status_code == 503
