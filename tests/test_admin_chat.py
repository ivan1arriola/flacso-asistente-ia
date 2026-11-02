"""Chat de prueba del panel: modo prueba, memoria aparte, permisos y reconstrucción al cambiar la clave."""

import re
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

import asistente.container as container
from asistente.application.respuesta import Opcion, Respuesta
from asistente.config import Settings
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore
from asistente.interfaces.meta.http import create_app

BASE = "https://prueba"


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
async def chat(tmp_path, monkeypatch):
    from asistente.interfaces.admin import _fallos

    _fallos.clear()
    construidas: list[tuple[Settings, AplicacionFalsa]] = []

    def construir(settings):
        app_falsa = AplicacionFalsa()
        construidas.append((settings, app_falsa))
        return app_falsa

    monkeypatch.setattr(container, "build_application", construir)
    url = f"sqlite+aiosqlite:///{tmp_path / 'chat.db'}"
    users = AdminUsuarioStore(url)
    await users.crear("admin", "clave-admin-suficientemente-larga", "admin")
    await users.crear("editora", "clave-editora-suficientemente-larga", "editor")
    await users.close()

    def crear(**cambios):
        base = dict(_env_file=None, admin_token="t" * 40, database_url=url,
                    gemini_api_key="clave-gemini", flacso_inquiries_token="token-real-de-consultas")
        app = create_app(Settings(**{**base, **cambios}), None)
        return app, httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)

    yield crear, construidas


async def entrar(http, usuario="admin", clave="clave-admin-suficientemente-larga"):
    r = await http.post("/admin/entrar", data={"usuario": usuario, "clave": clave})
    assert r.status_code == 303
    pagina = await http.get("/admin/chat")
    otra = await http.get("/admin/palabras")  # esta pantalla siempre tiene formularios
    csrf = re.search(r'name="csrf" value="([^"]+)"', otra.text).group(1)
    encontrada = re.search(r'data-conversacion="([^"]+)"', pagina.text)
    return csrf, encontrada.group(1) if encontrada else "a1b2c3d4e5f6", pagina


async def test_el_chat_responde_en_modo_prueba_y_con_memoria_aparte(chat):
    crear, construidas = chat
    app, http = crear()
    async with http:
        csrf, conv, pagina = await entrar(http)
        assert "Probar chat" in pagina.text and "modo prueba" in pagina.text
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})
        assert r.status_code == 200
        assert r.json() == {"texto": "Eco: Hola",
                            "opciones": [{"titulo": "Ver posgrados", "valor": "Quiero ver los posgrados", "url": ""}]}
        await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Otra"})

    assert len(construidas) == 1  # se reutiliza entre mensajes
    settings, falsa = construidas[0]
    assert settings.database_url == "" and settings.flacso_inquiries_token == ""  # nada real
    assert settings.retention_purge_enabled is False
    assert [m.text for m in falsa.agent.mensajes] == ["Hola", "Otra"]
    assert falsa.agent.mensajes[0].conversation_id == f"prueba:admin:{conv}"


async def test_sin_clave_de_gemini_explica_que_hay_que_cargarla(chat):
    crear, construidas = chat
    _, http = crear(gemini_api_key="")
    async with http:
        csrf, conv, pagina = await entrar(http)
        assert "Falta la clave de Gemini" in pagina.text and "/admin/configuracion" in pagina.text
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})
        assert r.status_code == 409 and "clave de Gemini" in r.json()["error"]
    assert construidas == []


async def test_exige_sesion_csrf_y_conversacion_valida(chat):
    crear, construidas = chat
    _, http = crear()
    async with http:
        assert (await http.get("/admin/chat")).status_code == 303
        assert (await http.post("/admin/api/chat", data={"texto": "x"})).status_code == 303
        csrf, conv, _ = await entrar(http)
        assert (await http.post("/admin/api/chat", data={"conversacion": conv, "texto": "x"})).status_code == 403
        malo = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": "../otra", "texto": "x"})
        assert malo.status_code == 400
        vacio = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "  "})
        assert vacio.status_code == 400
    assert all(not falsa.agent.mensajes for _, falsa in construidas)  # ningún mensaje llegó al asistente


async def test_un_editor_tambien_puede_probar_el_chat(chat):
    crear, construidas = chat
    _, http = crear()
    async with http:
        csrf, conv, _ = await entrar(http, "editora", "clave-editora-suficientemente-larga")
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})
        assert r.status_code == 200
    assert construidas[0][1].agent.mensajes[0].user_id == f"prueba:editora:{conv}"


async def test_al_cambiar_la_clave_se_reconstruye_y_se_cierra_la_anterior(chat):
    crear, construidas = chat
    app, http = crear()
    async with http:
        csrf, conv, _ = await entrar(http)
        await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Uno"})
        app.state.settings = app.state.settings.model_copy(update={"gemini_api_key": SecretStr("clave-nueva")})
        await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Dos"})
    assert len(construidas) == 2
    assert construidas[0][1].cerrada and not construidas[1][1].cerrada
    assert construidas[1][0].gemini_api_key.get_secret_value() == "clave-nueva"


async def test_si_el_asistente_falla_se_avisa_sin_detalles(chat):
    crear, construidas = chat
    _, http = crear()
    async with http:
        csrf, conv, _ = await entrar(http)
        await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Hola"})

        async def romper(mensaje):
            raise RuntimeError("clave-gemini-filtrada")

        construidas[0][1].agent.responder = romper
        r = await http.post("/admin/api/chat", data={"csrf": csrf, "conversacion": conv, "texto": "Otra"})
        assert r.status_code == 502 and "clave-gemini" not in r.text
