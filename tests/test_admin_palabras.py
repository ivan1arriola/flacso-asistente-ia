"""Panel de palabras clave: acceso, CSRF, validación y que no exponga la clave."""

import re
from types import SimpleNamespace

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta.comentarios import DisparadorStore
from asistente.interfaces.meta.http import create_app

TOKEN = "t" * 40
BASE = "https://prueba"


async def _noop():
    pass


@pytest.fixture
async def panel(tmp_path):
    store = DisparadorStore(f"sqlite+aiosqlite:///{tmp_path / 'p.db'}")

    def crear(token=TOKEN, con_comentarios=True):
        runtime = SimpleNamespace(disparadores=store if con_comentarios else None, start=_noop, close=_noop)
        app = create_app(Settings(_env_file=None, admin_token=token), runtime)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE, follow_redirects=False)

    yield crear, store
    await store.close()


async def _entrar(http):
    r = await http.post("/admin/palabras/entrar", data={"token": TOKEN})
    assert r.status_code == 303
    pagina = await http.get("/admin/palabras")
    return re.search(r"name='csrf' value='([0-9a-f]+)'", pagina.text).group(1), pagina


@pytest.mark.parametrize("token,con", [("", True), ("corto", True), (TOKEN, False)])
async def test_sin_clave_valida_o_sin_base_el_panel_no_existe(panel, token, con):
    crear, _ = panel
    async with crear(token, con) as http:
        for ruta in ("/admin/palabras", "/admin/palabras/entrar"):
            assert (await http.get(ruta)).status_code == 404


async def test_sin_sesion_redirige_a_entrar(panel):
    crear, _ = panel
    async with crear() as http:
        r = await http.get("/admin/palabras")
        assert r.status_code == 303 and r.headers["location"].endswith("/entrar")
        assert (await http.post("/admin/palabras/guardar", data={"id": "x"})).status_code == 303


async def test_clave_incorrecta_no_da_sesion(panel):
    crear, _ = panel
    async with crear() as http:
        r = await http.post("/admin/palabras/entrar", data={"token": "x" * 40})
        assert r.status_code == 200 and "incorrecta" in r.text and "set-cookie" not in r.headers
        assert (await http.get("/admin/palabras")).status_code == 303


async def test_la_cookie_es_segura_y_una_firmada_a_mano_no_sirve(panel):
    crear, _ = panel
    async with crear() as http:
        r = await http.post("/admin/palabras/entrar", data={"token": TOKEN})
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    async with crear() as otro:
        otro.cookies.set("admin_sesion", "9999999999.aa.firma-falsa", domain="prueba")
        assert (await otro.get("/admin/palabras")).status_code == 303


async def test_guardar_listar_probar_alternar_y_quitar(panel):
    crear, store = panel
    async with crear() as http:
        csrf, _ = await _entrar(http)
        r = await http.post("/admin/palabras/guardar", data={
            "csrf": csrf, "id": "genero", "palabras": "género, equidad", "respuesta": "ficha_programa",
            "objetivo": "Maestría en Género", "tipo": "maestria", "publicacion": "",
        })
        assert r.status_code == 303 and "Guardada" in r.headers["location"]
        [d] = await store.listar()
        assert d.palabras == ("género", "equidad") and d.parametros == {"programa": "Maestría en Género", "tipo": "maestria"}

        pagina = (await http.get("/admin/palabras", params={"probar": "GÉNERO!", "publicacion": "P1"})).text
        assert "responder → genero" in pagina

        await http.post("/admin/palabras/alternar", data={"csrf": csrf, "id": "genero"})
        assert not (await store.listar())[0].activo
        await http.post("/admin/palabras/quitar", data={"csrf": csrf, "id": "genero"})
        assert await store.listar() == []


async def test_rechaza_datos_invalidos_sin_guardar(panel):
    crear, store = panel
    async with crear() as http:
        csrf, _ = await _entrar(http)
        sin_palabras = await http.post("/admin/palabras/guardar", data={
            "csrf": csrf, "id": "x", "palabras": "", "respuesta": "ficha_programa", "objetivo": "A"})
        assert "error=" in sin_palabras.headers["location"]
        malo = await http.post("/admin/palabras/guardar", data={
            "csrf": csrf, "id": "y", "palabras": "a", "respuesta": "pedir_informacion"})
        assert "error=" in malo.headers["location"]
        assert await store.listar() == []


async def test_sin_csrf_o_con_csrf_ajeno_no_se_modifica_nada(panel):
    crear, store = panel
    async with crear() as http:
        await _entrar(http)
        for datos in ({}, {"csrf": "0" * 64}):
            r = await http.post("/admin/palabras/guardar", data={
                **datos, "id": "g", "palabras": "a", "respuesta": "eventos"})
            assert r.status_code == 403
        assert await store.listar() == []


async def test_el_panel_escapa_el_contenido_y_no_expone_la_clave(panel):
    from asistente.domain.comentarios import Disparador

    crear, store = panel
    await store.guardar(Disparador("x", ("<script>alert(1)</script>",), "eventos", {"consulta": "<b>"}))
    async with crear() as http:
        _, pagina = await _entrar(http)
        assert "<script>alert" not in pagina.text and "&lt;script&gt;" in pagina.text
        assert TOKEN not in pagina.text
        assert pagina.headers["cache-control"] == "no-store"


async def test_el_panel_funciona_sin_la_integracion_meta_usando_la_base(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'solo.db'}"
    app = create_app(Settings(_env_file=None, admin_token=TOKEN, database_url=url), None)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as http:
            assert (await http.post("/admin/palabras/entrar", data={"token": TOKEN})).status_code == 303
            assert (await http.get("/admin/palabras")).status_code == 200
