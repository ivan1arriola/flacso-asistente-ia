"""Pruebas de login, bloqueo por intentos y limpieza de fallos del panel."""

import asyncio
import re
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta import admin_usuarios
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore
from asistente.interfaces import admin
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


@pytest.fixture
def reloj_admin(monkeypatch):
    reloj = [1000.0]
    monkeypatch.setattr(admin, "time", SimpleNamespace(monotonic=lambda: reloj[0], time=time.time))
    return reloj


async def test_cinco_fallos_bloquean_al_usuario_pero_otro_puede_entrar(app_panel, reloj_admin):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_panel, client=("10.0.0.1", 12345)),
        base_url=BASE,
    ) as http_bloqueado:
        for intento, espera in enumerate((2, 4, 8, 16, 32), start=1):
            ahora = reloj_admin[0]
            fallo = await http_bloqueado.post("/admin/entrar", data={"usuario": "admin", "clave": "incorrecta"})
            assert "Usuario o clave incorrectos" in fallo.text
            assert admin._fallos["u:admin"][:2] == (intento, ahora + espera)
            assert admin._fallos["i:10.0.0.1"][:2] == (intento, ahora + espera)
            if intento < 5:
                reloj_admin[0] += espera + 0.5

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


async def test_fallos_se_reinician_tras_quince_minutos_sin_fallos(app_panel, reloj_admin):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_panel, client=("10.0.0.1", 12345)),
        base_url=BASE,
    ) as c1:
        await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})

        reloj_admin[0] = 1002.5
        await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})

        reloj_admin[0] = 1902
        fallo = await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})
        assert "Usuario o clave incorrectos" in fallo.text
        assert admin._fallos["u:viejo"][:2] == (3, 1910)

        reloj_admin[0] = 2802
        fallo = await c1.post("/admin/entrar", data={"usuario": "viejo", "clave": "incorrecta"})
        assert "Usuario o clave incorrectos" in fallo.text
        assert admin._fallos["u:viejo"] == admin._fallos["i:10.0.0.1"] == (1, 2804, 2802)

    reloj_admin[0] = 3702
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_panel, client=("10.0.0.2", 12345)),
        base_url=BASE,
    ) as c2:
        await c2.post("/admin/entrar", data={"usuario": "reciente", "clave": "incorrecta"})
    assert set(admin._fallos) == {"u:reciente", "i:10.0.0.2"}


async def test_login_reserva_cuenta_e_ip_y_limita_verificaciones(app_panel, monkeypatch):
    en_consulta, cuatro, cinco = asyncio.Event(), asyncio.Event(), asyncio.Event()
    consultar = asyncio.Event()
    terminar = threading.Event()
    loop = asyncio.get_running_loop()
    llamadas = []

    async def obtener(self, nombre):
        if nombre == "primera":
            en_consulta.set()
            await consultar.wait()
        return {"activo": True, "hash_clave": nombre}

    def verificar(clave, nombre):
        llamadas.append(nombre)
        if len(llamadas) == 4:
            loop.call_soon_threadsafe(cuatro.set)
        if len(llamadas) == 5:
            loop.call_soon_threadsafe(cinco.set)
        terminar.wait(5)
        return False

    async def entrar(nombre, ip):
        transport = httpx.ASGITransport(app=app_panel, client=(ip, 12345))
        async with httpx.AsyncClient(transport=transport, base_url=BASE) as http:
            return await http.post("/admin/entrar", data={"usuario": nombre, "clave": "incorrecta"})

    monkeypatch.setattr(AdminUsuarioStore, "obtener", obtener)
    monkeypatch.setattr(admin, "verificar_clave", verificar)
    primera = asyncio.create_task(entrar("primera", "10.0.0.1"))
    otros = []
    try:
        await asyncio.wait_for(en_consulta.wait(), 2)
        for nombre, ip in (("PRIMERA", "10.0.0.2"), ("otra", "10.0.0.1")):
            assert "Demasiados intentos" in (await entrar(nombre, ip)).text
        consultar.set()
        otros = [asyncio.create_task(entrar(f"usuario{i}", f"10.0.1.{i}")) for i in range(4)]
        await asyncio.wait_for(cuatro.wait(), 2)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(cinco.wait(), 0.05)
    finally:
        consultar.set()
        terminar.set()
        await asyncio.gather(primera, *otros)
    assert len(llamadas) == 5


@pytest.mark.parametrize("baja", [True, False], ids=["baja", "otra-clave"])
async def test_cambio_de_clave_respeta_un_cambio_concurrente(app_panel, monkeypatch, baja):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_panel), base_url=BASE) as http:
        clave_actual = "clave-editora-suficientemente-larga"
        clave_nueva = "clave-definitiva-larga"
        clave_concurrente = "clave-del-reinicio"
        ingreso = await http.post("/admin/entrar", data={"usuario": "editora", "clave": clave_actual})
        assert ingreso.status_code == 303
        pagina = await http.get("/admin/clave")
        csrf = re.search(r"""name=['"]csrf['"] value=['"]([^'"]+)['"]""", pagina.text)
        assert csrf is not None

        usuarios = app_panel.state.admin_usuarios
        to_thread = admin_usuarios.asyncio.to_thread

        async def calcular_con_cambio_concurrente(funcion, clave):
            calculado = await to_thread(funcion, clave)
            if clave == clave_nueva:
                if baja:
                    assert await usuarios.desactivar("editora")
                else:
                    assert await usuarios.cambiar_clave("editora", clave_concurrente)
            return calculado

        monkeypatch.setattr(admin_usuarios, "asyncio", SimpleNamespace(to_thread=calcular_con_cambio_concurrente))
        respuesta = await http.post(
            "/admin/clave",
            data={
                "csrf": csrf.group(1),
                "actual": clave_actual,
                "nueva": clave_nueva,
                "repetir": clave_nueva,
            },
        )

        despues = await usuarios.obtener("editora")
        assert despues["activo"] == (not baja)
        assert admin_usuarios.verificar_clave(clave_actual if baja else clave_concurrente, despues["hash_clave"])
        assert respuesta.status_code == 303
        assert respuesta.headers["location"] == "/admin/entrar"
        assert "set-cookie" not in respuesta.headers
