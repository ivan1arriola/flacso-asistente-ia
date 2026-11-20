"""Login, permisos y administración del panel."""

import re
from types import SimpleNamespace

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore, verificar_clave
from asistente.infrastructure.meta.comentarios import DisparadorStore
from asistente.interfaces.meta.http import create_app

BASE = "https://prueba"
TOKEN = "token-legado-de-prueba-con-mas-de-32-caracteres"


@pytest.fixture
async def panel(tmp_path):
    from asistente.interfaces.admin import _fallos
    _fallos.clear()
    url = f"sqlite+aiosqlite:///{tmp_path / 'panel.db'}"
    users = AdminUsuarioStore(url)
    await users.crear("admin", "clave-admin-suficientemente-larga", "admin")
    await users.crear("editora", "clave-editora-suficientemente-larga", "editor")
    await users.close()
    disparadores = DisparadorStore(url)

    async def noop(): pass
    runtime = SimpleNamespace(disparadores=disparadores, start=noop, close=noop)
    app = create_app(Settings(_env_file=None, admin_token=TOKEN, database_url=url), runtime)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as http:
        yield http, url
    await disparadores.close()


async def login(http, usuario="admin", clave="clave-admin-suficientemente-larga"):
    r = await http.post("/admin/entrar", data={"usuario": usuario, "clave": clave})
    assert r.status_code == 303
    pagina = await http.get("/admin/palabras")
    csrf = re.search(r"name='csrf' value='([^']+)'", pagina.text)
    if csrf is None:
        # Las vistas entregadas por Antigravity pueden usar comillas dobles.
        csrf = re.search(r'name="csrf" value="([^"]+)"', pagina.text)
    return csrf.group(1), pagina


async def test_login_usa_hash_scrypt_cookie_segura_y_encabezados(panel):
    http, _ = panel
    csrf, pagina = await login(http)
    assert csrf and "token-legado" not in pagina.text
    cookie = http.cookies.get("admin_sesion")
    assert cookie
    cabecera = pagina.headers
    assert cabecera["cache-control"] == "no-store"
    assert "default-src 'self'" in cabecera["content-security-policy"]
    assert cabecera["x-content-type-options"] == "nosniff"
    assert cabecera["referrer-policy"] == "no-referrer"


async def test_login_incorrecto_no_da_sesion(panel):
    http, _ = panel
    r = await http.post("/admin/entrar", data={"usuario": "admin", "clave": "incorrecta"})
    assert r.status_code == 200 and "set-cookie" not in r.headers


async def test_sesion_vencida_redirige_a_login(panel, monkeypatch):
    import asistente.interfaces.admin as admin
    http, _ = panel
    await login(http)
    ahora = admin.time.time()
    monkeypatch.setattr(admin.time, "time", lambda: ahora + 8 * 3600 + 1)
    r = await http.get("/admin/palabras")
    assert r.status_code == 303 and r.headers["location"].endswith("/entrar")


async def test_bloqueo_por_intentos_fallidos(panel):
    from asistente.interfaces.admin import _fallos
    http, _ = panel
    for _ in range(3):
        await http.post("/admin/entrar", data={"usuario": "nadie", "clave": "incorrecta"})
    bloqueado = await http.post("/admin/entrar", data={"usuario": "nadie", "clave": "incorrecta"})
    assert "Demasiados intentos" in bloqueado.text
    assert _fallos[("127.0.0.1", "nadie")][1] > 0


async def test_palabras_guardar_csrf_rol_y_escape(panel):
    http, url = panel
    csrf, _ = await login(http, "editora", "clave-editora-suficientemente-larga")
    r = await http.post("/admin/palabras/guardar", data={
        "csrf": csrf, "id": "genero", "palabras": "género", "respuesta": "eventos", "publicacion": "",
    })
    assert r.status_code == 303
    bad = await http.post("/admin/palabras/guardar", data={"id": "otro"})
    assert bad.status_code == 403
    assert (await http.get("/admin/usuarios")).status_code == 403
    assert (await http.post("/admin/estado/cerrar", data={"csrf": csrf, "clave_evento": "x", "tipo": "mensaje"})).status_code == 403
    store = DisparadorStore(url)
    [d] = await store.listar()
    assert d.id == "genero"
    await store.close()


async def test_bootstrap_con_admin_token_obliga_cambio_y_clave_definitiva(panel, tmp_path):
    from asistente.interfaces.admin import _fallos
    _fallos.clear()
    url = f"sqlite+aiosqlite:///{tmp_path / 'nuevo.db'}"
    app = create_app(Settings(_env_file=None, admin_token=TOKEN, database_url=url), None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as http:
        r = await http.post("/admin/entrar", data={"usuario": "admin", "clave": TOKEN})
        assert r.status_code == 303 and r.headers["location"].endswith("/clave")
        page = await http.get("/admin/clave")
        match = re.search(r'name="csrf" value="([^"]+)"', page.text)
        csrf = match.group(1) if match else re.search(r"name='csrf' value='([^']+)'", page.text).group(1)
        r = await http.post("/admin/clave", data={"csrf": csrf, "actual": TOKEN, "nueva": "clave-definitiva-larga", "repetir": "clave-definitiva-larga"})
        assert r.status_code == 303
        assert (await http.get("/admin/palabras")).status_code == 200
        users = AdminUsuarioStore(url)
        u = await users.obtener("admin")
        assert verificar_clave("clave-definitiva-larga", u["hash_clave"])
        assert not verificar_clave(TOKEN, u["hash_clave"])
        await users.close()


async def test_roles_configuracion_no_expone_secretos_y_static_publico(panel):
    http, _ = panel
    csrf, _ = await login(http)
    usuarios = await http.get("/admin/usuarios")
    assert usuarios.status_code == 200
    config = await http.get("/admin/configuracion")
    assert TOKEN not in config.text and "token-legado-de-prueba" not in config.text
    assert (await http.get("/admin/static/admin.js")).status_code == 200


async def test_admin_crea_y_desactiva_usuario(panel):
    http, url = panel
    csrf, _ = await login(http)
    creado = await http.post("/admin/usuarios/crear", data={
        "csrf": csrf, "usuario": "nueva", "rol": "editor", "clave": "una-clave-suficiente",
    })
    assert creado.status_code == 303
    store = AdminUsuarioStore(url)
    usuario = await store.obtener("nueva")
    assert usuario["activo"] and verificar_clave("una-clave-suficiente", usuario["hash_clave"])
    await store.close()
    await http.post("/admin/usuarios/desactivar", data={"csrf": csrf, "usuario": "nueva"})
    store = AdminUsuarioStore(url)
    assert not (await store.obtener("nueva"))["activo"]
    await store.close()


async def test_usuario_desactivado_pierde_la_sesion_activa(panel):
    http, _ = panel
    await login(http, "editora", "clave-editora-suficientemente-larga")
    admin_http = http
    # Abrí un segundo cliente para la acción administrativa.
    transport = admin_http._transport
    async with httpx.AsyncClient(transport=transport, base_url=BASE) as admin_client:
        csrf, _ = await login(admin_client)
        r = await admin_client.post("/admin/usuarios/desactivar", data={"csrf": csrf, "usuario": "editora"})
        assert r.status_code == 303
    assert (await http.get("/admin/palabras")).status_code == 303


async def test_la_clave_minima_es_de_11_caracteres(panel):
    from asistente.infrastructure.meta.admin_usuarios import MIN_CLAVE

    http, url = panel
    assert MIN_CLAVE == 11
    csrf, _ = await login(http)
    for nombre, clave, creado in (("corta", "a" * 10, False), ("justa", "a" * 11, True)):
        r = await http.post("/admin/usuarios/crear", data={"csrf": csrf, "usuario": nombre, "rol": "editor", "clave": clave})
        store = AdminUsuarioStore(url)
        assert (await store.obtener(nombre) is not None) is creado, (nombre, r.status_code)
        await store.close()


async def test_el_panel_guarda_una_lista_de_propuestas_separada_por_punto_y_coma(panel):
    http, url = panel
    csrf, _ = await login(http)
    r = await http.post("/admin/palabras/guardar", data={
        "csrf": csrf, "id": "inau", "palabras": "", "respuesta": "elegir_programa",
        "objetivo": "Maestría A; Diploma B ;; Seminario C", "publicacion": "17900000000000001",
    })
    assert r.status_code == 303 and "Guardada" in r.headers["location"]
    store = DisparadorStore(url)
    [d] = await store.listar()
    assert d.respuesta == "elegir_programa" and d.parametros == {"programas": ["Maestría A", "Diploma B", "Seminario C"]}
    pagina = (await http.get("/admin/palabras")).text
    assert "Maestría A; Diploma B; Seminario C" in pagina
    una = await http.post("/admin/palabras/guardar", data={
        "csrf": csrf, "id": "x", "palabras": "", "respuesta": "elegir_programa", "objetivo": "Solo una", "publicacion": "17900000000000001",
    })
    assert "error=Los+par" in una.headers["location"]
    await store.close()


async def test_el_panel_guarda_ids_de_historias_y_anuncios(panel):
    http, url = panel
    csrf, pagina = await login(http)
    assert "Las historias se cargan por ID porque no tienen epígrafe." in pagina.text
    ids = {
        "historia": "18000000000000001",
        "anuncio": "120000000000000001",
        "id_compuesto": "120000000000000001_18000000000000001",
        "ref_anuncio": "convocatoria_diploma",
    }
    for nombre, ident in ids.items():
        r = await http.post("/admin/palabras/guardar", data={
            "csrf": csrf, "id": nombre, "respuesta": "ficha_programa",
            "objetivo": "Diploma de prueba", "publicacion": ident,
        })
        assert r.status_code == 303 and "Guardada" in r.headers["location"]
    store = DisparadorStore(url)
    try:
        assert {d.id: d.publicacion for d in await store.listar()} == ids
    finally:
        await store.close()
