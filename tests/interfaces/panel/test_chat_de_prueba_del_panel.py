"""Chat de prueba del panel: modo prueba, memoria aparte, permisos y reconstrucción al cambiar la clave."""

import re

import pytest
from pydantic import SecretStr

import asistente.container as container
from asistente.application.respuesta import Opcion, Respuesta
from dobles_panel import CLAVE_ADMIN, CLAVE_EDITORA, csrf_de, fallos_limpios, panel  # noqa: F401


class AgenteFalso:
    def __init__(self):
        self.mensajes = []

    async def responder(self, mensaje):
        self.mensajes.append(mensaje)
        return Respuesta(f"Eco: {mensaje.text}", (Opcion("Ver posgrados", "Quiero ver los posgrados"),))


class AplicacionFalsa:
    def __init__(self):
        self.agent = AgenteFalso()
        self.cerrada = False

    async def close(self):
        self.cerrada = True


@pytest.fixture
def construidas(monkeypatch):
    lista: list[tuple] = []

    def construir(settings):
        falsa = AplicacionFalsa()
        lista.append((settings, falsa))
        return falsa

    monkeypatch.setattr(container, "build_application", construir)
    return lista


def _abrir(panel, **ajustes):
    app = panel.app(admin_token="t" * 40, gemini_api_key="clave-gemini", flacso_inquiries_token="token-real-de-consultas" * 2,
                    **ajustes)
    return app, panel.http(app)


async def _entrar(http, usuario="admin", clave=CLAVE_ADMIN):
    assert (await http.post("/admin/entrar", data={"usuario": usuario, "clave": clave})).status_code == 303
    pagina = await http.get("/admin/chat")
    csrf = csrf_de((await http.get("/admin/palabras")).text)
    encontrada = re.search(r'data-conversacion="([^"]+)"', pagina.text)
    return csrf, encontrada.group(1) if encontrada else "a1b2c3d4e5f6", pagina


async def test_chat_cuando_se_escribe_responde_en_modo_prueba_y_con_memoria_aparte(panel, construidas):
    _, http = _abrir(panel)
    async with http:
        csrf, conv, pagina = await _entrar(http)
        assert "Probar chat" in pagina.text and "modo prueba" in pagina.text
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})
        assert r.status_code == 200
        assert r.json() == {"texto": "Eco: Hola",
                            "opciones": [{"titulo": "Ver posgrados", "valor": "Quiero ver los posgrados", "url": ""}]}
        await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Otra"})
    assert len(construidas) == 1
    settings, falsa = construidas[0]
    assert settings.database_url == "" and settings.flacso_inquiries_token.get_secret_value() == ""
    assert settings.retention_purge_enabled is False
    assert [m.text for m in falsa.agent.mensajes] == ["Hola", "Otra"]
    assert falsa.agent.mensajes[0].conversation_id == f"prueba:admin:{conv}"


async def test_chat_cuando_falta_la_clave_de_gemini_explica_que_hay_que_cargarla(panel, construidas):
    app = panel.app(admin_token="t" * 40, gemini_api_key="")
    async with panel.http(app) as http:
        csrf, conv, pagina = await _entrar(http)
        assert "Falta la clave de Gemini" in pagina.text and "/admin/configuracion" in pagina.text
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})
        assert r.status_code == 409 and "clave de Gemini" in r.json()["error"]
    assert construidas == []


async def test_chat_cuando_no_hay_sesion_csrf_o_conversacion_valida_no_llega_al_asistente(panel, construidas):
    _, http = _abrir(panel)
    async with http:
        assert (await http.get("/admin/chat")).status_code == 303
        assert (await http.post("/admin/api/chat", data={"texto": "x"})).status_code == 303
        csrf, conv, _ = await _entrar(http)
        assert (await http.post("/admin/api/chat", data={"conversacion": conv, "texto": "x"})).status_code == 403
        malo = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": "../otra", "texto": "x"})
        assert malo.status_code == 400
        vacio = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "  "})
        assert vacio.status_code == 400
    assert all(not falsa.agent.mensajes for _, falsa in construidas)


async def test_chat_cuando_escribe_un_editor_tambien_responde(panel, construidas):
    _, http = _abrir(panel)
    async with http:
        csrf, conv, _ = await _entrar(http, "editora", CLAVE_EDITORA)
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})
        assert r.status_code == 200
    assert construidas[0][1].agent.mensajes[0].user_id == f"prueba:editora:{conv}"


async def test_chat_cuando_cambia_la_clave_de_gemini_reconstruye_y_cierra_la_anterior(panel, construidas):
    app, http = _abrir(panel)
    async with http:
        csrf, conv, _ = await _entrar(http)
        await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Uno"})
        app.state.settings = app.state.settings.model_copy(update={"gemini_api_key": SecretStr("clave-nueva")})
        await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Dos"})
    assert len(construidas) == 2
    assert construidas[0][1].cerrada and not construidas[1][1].cerrada
    assert construidas[1][0].gemini_api_key.get_secret_value() == "clave-nueva"


async def test_chat_cuando_no_se_puede_armar_el_asistente_responde_409_sin_detalles(panel, monkeypatch):
    def romper(settings):
        raise RuntimeError("clave-gemini-filtrada")

    monkeypatch.setattr(container, "build_application", romper)
    _, http = _abrir(panel)
    async with http:
        csrf, conv, pagina = await _entrar(http)
        assert "No se pudo armar el asistente" in pagina.text
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})
    assert r.status_code == 409 and "clave-gemini" not in r.text


async def test_chat_cuando_el_asistente_falla_avisa_sin_detalles(panel, construidas):
    _, http = _abrir(panel)
    async with http:
        csrf, conv, _ = await _entrar(http)
        await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})

        async def romper(mensaje):
            raise RuntimeError("clave-gemini-filtrada")

        construidas[0][1].agent.responder = romper
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Otra"})
    assert r.status_code == 502 and "clave-gemini" not in r.text
