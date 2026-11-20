"""Pruebas de login, bloqueo por intentos y limpieza de fallos del panel."""

import re
import time
from types import SimpleNamespace

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore
from asistente.interfaces.meta.http import create_app

BASE = "https://prueba"
TOKEN = "token-legado-de-prueba-con-mas-de-32-caracteres"


@pytest.fixture
async def app_panel(tmp_path):
    from asistente.interfaces.admin import _fallos

    _fallos.clear()
    url = f"sqlite+aiosqlite:///{tmp_path / 'login.db'}"
    users = AdminUsuarioStore(url)
    await users.crear("admin", "clave-admin-suficientemente-larga", "admin")
    await users.crear("editora", "clave-editora-suficientemente-larga", "editor")
    await users.close()

    app = create_app(Settings(_env_file=None, admin_token=TOKEN, database_url=url), None)
    yield app
    if getattr(app.state, "admin_usuarios", None) is not None:
        await app.state.admin_usuarios.close()
    if getattr(app.state, "admin_disparadores", None) is not None:
        await app.state.admin_disparadores.close()


async def test_cinco_fallos_bloquean_al_usuario_pero_otro_puede_entrar(app_panel):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_panel, client=("10.0.0.1", 12345)),
        base_url=BASE,
    ) as http_bloqueado:
        ultima = None
        for _ in range(5):
            ultima = await http_bloqueado.post("/admin/entrar", data={"usuario": "admin", "clave": "incorrecta"})
        assert ultima is not None and "Demasiados intentos" in ultima.text

        con_clave_correcta = await http_bloqueado.post(
            "/admin/entrar",
            data={"usuario": "admin", "clave": "clave-admin-suficientemente-larga"},
        )
        assert "Demasiados intentos" in con_clave_correcta.text

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_panel, client=("10.0.0.2", 12345)),
        base_url=BASE,
    ) as http_otro:
        admin_desde_otra_ip = await http_otro.post(
            "/admin/entrar",
            data={"usuario": "admin", "clave": "clave-admin-suficientemente-larga"},
        )
        assert "Demasiados intentos" in admin_desde_otra_ip.text

        otro = await http_otro.post(
            "/admin/entrar",
            data={"usuario": "editora", "clave": "clave-editora-suficientemente-larga"},
        )
        assert otro.status_code == 303 and otro.headers["location"].endswith("/palabras")
        assert (await http_otro.get("/admin/palabras")).status_code == 200


async def test_tras_cambiar_la_clave_de_arranque_el_admin_token_no_sirve_para_entrar(tmp_path):
    from asistente.interfaces.admin import _fallos

    _fallos.clear()
    url = f"sqlite+aiosqlite:///{tmp_path / 'arranque.db'}"
    app = create_app(Settings(_env_file=None, admin_token=TOKEN, database_url=url), None)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as http:
            r = await http.post("/admin/entrar", data={"usuario": "admin", "clave": TOKEN})
            assert r.status_code == 303 and r.headers["location"].endswith("/clave")
            pagina = await http.get("/admin/clave")
            match = re.search(r'name="csrf" value="([^"]+)"', pagina.text) or re.search(
                r"name='csrf' value='([^']+)'", pagina.text
            )
            assert match is not None
            cambio = await http.post(
                "/admin/clave",
                data={
                    "csrf": match.group(1),
                    "actual": TOKEN,
                    "nueva": "clave-definitiva-larga",
                    "repetir": "clave-definitiva-larga",
                },
            )
            assert cambio.status_code == 303 and cambio.headers["location"].endswith("/palabras")

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as nuevo_cliente:
            con_token = await nuevo_cliente.post("/admin/entrar", data={"usuario": "admin", "clave": TOKEN})
            assert con_token.status_code == 200
            assert "set-cookie" not in con_token.headers
            assert "Usuario o clave incorrectos" in con_token.text
            assert (await nuevo_cliente.get("/admin/palabras")).headers["location"].endswith("/entrar")
    finally:
        if getattr(app.state, "admin_usuarios", None) is not None:
            await app.state.admin_usuarios.close()
        if getattr(app.state, "admin_disparadores", None) is not None:
            await app.state.admin_disparadores.close()


async def test_fallos_no_conserva_entradas_vencidas(app_panel, monkeypatch):
    import asistente.interfaces.admin as admin
    from asistente.interfaces.admin import _fallos

    reloj = [1000.0]
    # Solo el `time` de admin: parchear el módulo global congela el reloj de asyncio y cuelga el sleep.
    monkeypatch.setattr(admin, "time", SimpleNamespace(monotonic=lambda: reloj[0], time=time.time))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_panel, client=("10.0.0.1", 12345)),
        base_url=BASE,
    ) as c1:
        await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})
    assert "u:viejo" in _fallos and "i:10.0.0.1" in _fallos

    reloj[0] = 1001.0
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_panel, client=("10.0.0.2", 12345)),
        base_url=BASE,
    ) as c2:
        await c2.post("/admin/entrar", data={"usuario": "reciente", "clave": "incorrecta"})
    assert "u:reciente" in _fallos and "i:10.0.0.2" in _fallos

    # A los 1002.5 s vencieron las entradas de t=1000 (hasta=1002), pero siguen vigentes las de t=1001 (hasta=1003).
    reloj[0] = 1002.5
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_panel, client=("10.0.0.3", 12345)),
        base_url=BASE,
    ) as c3:
        r = await c3.post(
            "/admin/entrar",
            data={"usuario": "editora", "clave": "clave-editora-suficientemente-larga"},
        )
        assert r.status_code == 303
        assert "u:viejo" not in _fallos and "i:10.0.0.1" not in _fallos
        assert "u:reciente" in _fallos and "i:10.0.0.2" in _fallos

        reloj[0] = 1005.0
        r2 = await c3.post(
            "/admin/entrar",
            data={"usuario": "editora", "clave": "clave-editora-suficientemente-larga"},
        )
        assert r2.status_code == 303
        assert _fallos == {}
