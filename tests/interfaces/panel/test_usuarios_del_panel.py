"""Usuarios, roles y CSRF del panel."""

import pytest

from asistente.infrastructure.meta import admin_usuarios
from asistente.infrastructure.meta.admin_usuarios import MIN_CLAVE, AdminUsuarioStore, verificar_clave
from dobles_panel import (  # noqa: F401
    CLAVE_ADMIN, CLAVE_EDITORA, TOKEN, csrf_de, entrar, fallos_limpios, panel,
)


@pytest.fixture
def con_panel(panel):
    return panel, panel.app()


# --- Roles -------------------------------------------------------------------------------------------


async def test_roles_cuando_un_editor_entra_a_acciones_de_admin_recibe_403(con_panel):
    panel, app = con_panel
    async with panel.http(app) as http:
        await entrar(http, "editora", CLAVE_EDITORA)
        assert (await http.get("/admin/usuarios")).status_code == 403


async def test_roles_cuando_entra_un_admin_ve_usuarios_y_los_estaticos_son_publicos_sin_secretos(con_panel):
    panel, app = con_panel
    async with panel.http(app) as http:
        await entrar(http)
        assert (await http.get("/admin/usuarios")).status_code == 200
        assert TOKEN not in (await http.get("/admin/configuracion")).text
        assert (await http.get("/admin/static/admin.js")).status_code == 200


async def test_sin_sesion_las_pantallas_del_panel_redirigen_a_entrar(con_panel):
    panel, app = con_panel
    async with panel.http(app) as http:
        for ruta in ("/admin/usuarios", "/admin/configuracion", "/admin/chat", "/admin/clave", "/admin/moderacion"):
            r = await http.get(ruta)
            assert r.status_code == 303 and r.headers["location"] == "/admin/entrar", ruta


# --- Usuarios ----------------------------------------------------------------------------------------


async def test_usuarios_cuando_el_admin_crea_y_desactiva_a_alguien_queda_guardado(con_panel):
    panel, app = con_panel
    async with panel.http(app) as http:
        csrf = await entrar(http)
        creado = await http.post("/admin/usuarios/crear", data={
            "csrf": csrf, "usuario": "nueva", "rol": "editor", "clave": "una-clave-suficiente"})
        assert creado.status_code == 303
        assert "nueva" in (await http.get("/admin/usuarios")).text
        await http.post("/admin/usuarios/desactivar", data={"csrf": csrf, "usuario": "nueva"})
    store = AdminUsuarioStore(panel.url)
    cuenta = await store.obtener("nueva")
    await store.close()
    assert not cuenta["activo"] and verificar_clave("una-clave-suficiente", cuenta["hash_clave"])


@pytest.mark.parametrize("datos", [
    {"usuario": "x", "rol": "editor", "clave": "corta"},
    {"usuario": "x", "rol": "dueño", "clave": "una-clave-suficiente"},
    {"usuario": "con espacios", "rol": "editor", "clave": "una-clave-suficiente"},
    {"usuario": "x", "rol": "editor", "clave": TOKEN},
], ids=["clave-corta", "rol-invalido", "nombre-invalido", "clave-igual-al-token"])
async def test_usuarios_cuando_los_datos_de_alta_son_invalidos_responde_400(con_panel, datos):
    panel, app = con_panel
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/usuarios/crear", data={"csrf": csrf, **datos})
    assert r.status_code == 400


async def test_usuarios_la_clave_minima_es_de_11_caracteres(con_panel):
    panel, app = con_panel
    assert MIN_CLAVE == 11
    async with panel.http(app) as http:
        csrf = await entrar(http)
        for nombre, clave, creado in (("corta", "a" * 10, False), ("justa", "a" * 11, True)):
            await http.post("/admin/usuarios/crear", data={"csrf": csrf, "usuario": nombre, "rol": "editor", "clave": clave})
            store = AdminUsuarioStore(panel.url)
            assert (await store.obtener(nombre) is not None) is creado
            await store.close()


async def test_usuarios_cuando_se_desactiva_al_unico_admin_responde_400(con_panel):
    panel, app = con_panel
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/usuarios/desactivar", data={"csrf": csrf, "usuario": "admin"})
    assert r.status_code == 400


async def test_usuarios_cuando_se_desactiva_a_alguien_pierde_la_sesion_activa(con_panel):
    panel, app = con_panel
    async with panel.http(app) as editora, panel.http(app) as admin_http:
        await entrar(editora, "editora", CLAVE_EDITORA)
        csrf = await entrar(admin_http)
        r = await admin_http.post("/admin/usuarios/desactivar", data={"csrf": csrf, "usuario": "editora"})
        assert r.status_code == 303
        assert (await editora.get("/admin/chat")).status_code == 303


async def test_usuarios_cuando_se_reinicia_una_clave_se_puede_entrar_con_la_nueva(con_panel):
    panel, app = con_panel
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/usuarios/reiniciar", data={"csrf": csrf, "usuario": "editora", "clave": "clave-reiniciada-ok"})
        assert r.status_code == 303
    async with panel.http(app) as otra:
        assert (await otra.post("/admin/entrar", data={"usuario": "editora", "clave": "clave-reiniciada-ok"})).status_code == 303


@pytest.mark.parametrize("clave", ["corta", TOKEN])
async def test_usuarios_cuando_la_clave_reiniciada_es_corta_o_el_token_responde_400(con_panel, clave):
    panel, app = con_panel
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/usuarios/reiniciar", data={"csrf": csrf, "usuario": "admin", "clave": clave})
    assert r.status_code == 400
    store = AdminUsuarioStore(panel.url)
    cuenta = await store.obtener("admin")
    await store.close()
    assert verificar_clave(CLAVE_ADMIN, cuenta["hash_clave"])
