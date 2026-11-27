"""Palabras clave, usuarios, roles y CSRF del panel."""

import re
from types import SimpleNamespace

import httpx
import pytest

from asistente.infrastructure.meta import admin_usuarios
from asistente.infrastructure.meta.admin_usuarios import MIN_CLAVE, AdminUsuarioStore, verificar_clave
from asistente.infrastructure.meta.comentarios import DisparadorStore
from dobles_panel import (  # noqa: F401
    CLAVE_ADMIN, CLAVE_EDITORA, TOKEN, csrf_de, entrar, fallos_limpios, panel, sin_hacer,
)


@pytest.fixture
async def con_disparadores(panel):
    disparadores = DisparadorStore(panel.url)
    runtime = SimpleNamespace(disparadores=disparadores, start=sin_hacer, close=sin_hacer)
    yield panel, panel.app(runtime=runtime)
    await disparadores.close()


async def _guardados(url):
    store = DisparadorStore(url)
    try:
        return await store.listar()
    finally:
        await store.close()


def _form(csrf, **campos):
    return {"csrf": csrf, "id": "genero", "palabras": "género", "respuesta": "eventos", "publicacion": "", **campos}


# --- Palabras clave ----------------------------------------------------------------------------------


async def test_palabras_cuando_un_editor_guarda_con_csrf_se_crea_el_disparador(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http, "editora", CLAVE_EDITORA)
        r = await http.post("/admin/palabras/guardar", data=_form(csrf))
    assert r.status_code == 303 and "Guardada" in r.headers["location"]
    [d] = await _guardados(panel.url)
    assert d.id == "genero" and d.palabras == ("género",)


async def test_palabras_cuando_falta_el_csrf_rechaza_el_guardado(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        await entrar(http)
        r = await http.post("/admin/palabras/guardar", data={"id": "otro"})
    assert r.status_code == 403 and await _guardados(panel.url) == []


async def test_palabras_cuando_se_guarda_dos_veces_el_mismo_id_edita_el_disparador(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        await http.post("/admin/palabras/guardar", data=_form(csrf))
        await http.post("/admin/palabras/guardar", data=_form(csrf, palabras="género, mujeres"))
    [d] = await _guardados(panel.url)
    assert d.palabras == ("género", "mujeres")


async def test_palabras_cuando_se_alterna_cambia_el_estado_y_cuando_no_existe_avisa(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        await http.post("/admin/palabras/guardar", data=_form(csrf))
        ok = await http.post("/admin/palabras/alternar", data={"csrf": csrf, "id": "genero"})
        assert "Actualizada" in ok.headers["location"] and not (await _guardados(panel.url))[0].activo
        falta = await http.post("/admin/palabras/alternar", data={"csrf": csrf, "id": "nadie"})
        assert "error=No+existe" in falta.headers["location"]


async def test_palabras_cuando_se_quita_borra_el_disparador_y_cuando_no_existe_avisa(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        await http.post("/admin/palabras/guardar", data=_form(csrf))
        ok = await http.post("/admin/palabras/quitar", data={"csrf": csrf, "id": "genero"})
        assert "Quitada" in ok.headers["location"] and await _guardados(panel.url) == []
        falta = await http.post("/admin/palabras/quitar", data={"csrf": csrf, "id": "genero"})
        assert "error=No+existe" in falta.headers["location"]


async def test_palabras_cuando_el_disparador_es_invalido_vuelve_con_el_motivo(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/palabras/guardar", data=_form(csrf, id="", respuesta="inexistente"))
    assert "error=" in r.headers["location"] and await _guardados(panel.url) == []


async def test_palabras_cuando_se_prueba_una_frase_muestra_la_decision(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        await http.post("/admin/palabras/guardar", data=_form(csrf))
        pagina = await http.get("/admin/palabras", params={"probar": "género"})
    assert "genero" in pagina.text


async def test_palabras_cuando_la_lista_de_propuestas_viene_separada_por_punto_y_coma_la_guarda_como_lista(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/palabras/guardar", data=_form(
            csrf, id="inau", palabras="", respuesta="elegir_programa",
            objetivo="Maestría A; Diploma B ;; Seminario C", publicacion="17900000000000001"))
        assert r.status_code == 303 and "Guardada" in r.headers["location"]
        [d] = await _guardados(panel.url)
        assert d.parametros == {"programas": ["Maestría A", "Diploma B", "Seminario C"]}
        assert "Maestría A; Diploma B; Seminario C" in (await http.get("/admin/palabras")).text
        una = await http.post("/admin/palabras/guardar", data=_form(
            csrf, id="x", palabras="", respuesta="elegir_programa", objetivo="Solo una", publicacion="17900000000000001"))
    assert "error=Los+par" in una.headers["location"]


async def test_palabras_cuando_la_publicacion_es_historia_anuncio_o_ref_guarda_el_id_tal_cual(con_disparadores):
    panel, app = con_disparadores
    ids = {"historia": "18000000000000001", "anuncio": "120000000000000001",
           "id_compuesto": "120000000000000001_18000000000000001", "ref_anuncio": "convocatoria_diploma"}
    async with panel.http(app) as http:
        csrf = await entrar(http)
        pagina = await http.get("/admin/palabras")
        assert "Las historias se cargan por ID porque no tienen epígrafe." in pagina.text
        for nombre, ident in ids.items():
            r = await http.post("/admin/palabras/guardar", data=_form(
                csrf, id=nombre, respuesta="ficha_programa", objetivo="Diploma de prueba", publicacion=ident))
            assert r.status_code == 303 and "Guardada" in r.headers["location"]
    assert {d.id: d.publicacion for d in await _guardados(panel.url)} == ids


async def test_palabras_cuando_el_tipo_no_es_cualquiera_lo_guarda_como_parametro(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        await http.post("/admin/palabras/guardar", data=_form(
            csrf, respuesta="ficha_programa", objetivo="Diploma de prueba", tipo="diploma"))
    [d] = await _guardados(panel.url)
    assert d.parametros == {"programa": "Diploma de prueba", "tipo": "diploma"}


# --- Roles -------------------------------------------------------------------------------------------


async def test_roles_cuando_un_editor_entra_a_acciones_de_admin_recibe_403(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http, "editora", CLAVE_EDITORA)
        assert (await http.get("/admin/usuarios")).status_code == 403
        cerrar = await http.post("/admin/estado/cerrar", data={"csrf": csrf, "clave_evento": "x", "tipo": "mensaje"})
        assert cerrar.status_code == 403


async def test_roles_cuando_entra_un_admin_ve_usuarios_y_los_estaticos_son_publicos_sin_secretos(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        await entrar(http)
        assert (await http.get("/admin/usuarios")).status_code == 200
        assert TOKEN not in (await http.get("/admin/configuracion")).text
        assert (await http.get("/admin/static/admin.js")).status_code == 200


async def test_sin_sesion_las_pantallas_del_panel_redirigen_a_entrar(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        for ruta in ("/admin/palabras", "/admin/estado", "/admin/usuarios", "/admin/configuracion", "/admin/chat",
                     "/admin/clave", "/admin/moderacion", "/admin/publicaciones"):
            r = await http.get(ruta)
            assert r.status_code == 303 and r.headers["location"] == "/admin/entrar", ruta


async def test_estado_cuando_entra_un_usuario_muestra_las_bandejas(con_disparadores):
    panel, app = con_disparadores
    runtime = SimpleNamespace(
        disparadores=app.state.runtime.disparadores, start=sin_hacer, close=sin_hacer,
        store=SimpleNamespace(recuentos=_recuentos, revisiones=_revisiones), comentarios=None)
    app.state.runtime = runtime
    async with panel.http(app) as http:
        await entrar(http)
        pagina = await http.get("/admin/estado")
    assert pagina.status_code == 200
    assert "No hay mensajes registrados en la bandeja." in pagina.text
    assert "No hay elementos pendientes de revisión." in pagina.text


async def test_estado_cuando_una_revision_es_de_cuenta_no_configurada_la_muestra_en_castellano(con_disparadores):
    panel, app = con_disparadores

    async def revisiones():
        return [{"clave_evento": "k1", "codigo": "account_not_configured"}]

    app.state.runtime = SimpleNamespace(
        disparadores=app.state.runtime.disparadores, start=sin_hacer, close=sin_hacer,
        store=SimpleNamespace(recuentos=_recuentos, revisiones=revisiones), comentarios=None)
    async with panel.http(app) as http:
        await entrar(http)
        pagina = await http.get("/admin/estado")
    assert "Cuenta ya no configurada <code>account_not_configured</code>" in pagina.text


async def _recuentos():
    return {}


async def _revisiones():
    return []


# --- Usuarios ----------------------------------------------------------------------------------------


async def test_usuarios_cuando_el_admin_crea_y_desactiva_a_alguien_queda_guardado(con_disparadores):
    panel, app = con_disparadores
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
async def test_usuarios_cuando_los_datos_de_alta_son_invalidos_responde_400(con_disparadores, datos):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/usuarios/crear", data={"csrf": csrf, **datos})
    assert r.status_code == 400


async def test_usuarios_la_clave_minima_es_de_11_caracteres(con_disparadores):
    panel, app = con_disparadores
    assert MIN_CLAVE == 11
    async with panel.http(app) as http:
        csrf = await entrar(http)
        for nombre, clave, creado in (("corta", "a" * 10, False), ("justa", "a" * 11, True)):
            await http.post("/admin/usuarios/crear", data={"csrf": csrf, "usuario": nombre, "rol": "editor", "clave": clave})
            store = AdminUsuarioStore(panel.url)
            assert (await store.obtener(nombre) is not None) is creado
            await store.close()


async def test_usuarios_cuando_se_desactiva_al_unico_admin_responde_400(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/usuarios/desactivar", data={"csrf": csrf, "usuario": "admin"})
    assert r.status_code == 400


async def test_usuarios_cuando_se_desactiva_a_alguien_pierde_la_sesion_activa(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as editora, panel.http(app) as admin_http:
        await entrar(editora, "editora", CLAVE_EDITORA)
        csrf = await entrar(admin_http)
        r = await admin_http.post("/admin/usuarios/desactivar", data={"csrf": csrf, "usuario": "editora"})
        assert r.status_code == 303
        assert (await editora.get("/admin/palabras")).status_code == 303


async def test_usuarios_cuando_se_reinicia_una_clave_se_puede_entrar_con_la_nueva(con_disparadores):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/usuarios/reiniciar", data={"csrf": csrf, "usuario": "editora", "clave": "clave-reiniciada-ok"})
        assert r.status_code == 303
    async with panel.http(app) as otra:
        assert (await otra.post("/admin/entrar", data={"usuario": "editora", "clave": "clave-reiniciada-ok"})).status_code == 303


@pytest.mark.parametrize("clave", ["corta", TOKEN])
async def test_usuarios_cuando_la_clave_reiniciada_es_corta_o_el_token_responde_400(con_disparadores, clave):
    panel, app = con_disparadores
    async with panel.http(app) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/usuarios/reiniciar", data={"csrf": csrf, "usuario": "admin", "clave": clave})
    assert r.status_code == 400
    store = AdminUsuarioStore(panel.url)
    cuenta = await store.obtener("admin")
    await store.close()
    assert verificar_clave(CLAVE_ADMIN, cuenta["hash_clave"])
