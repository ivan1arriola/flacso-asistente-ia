"""Panel /admin/publicaciones: lista con filtros, buscar nuevas, editor de casillas y edición del aviso de Telegram."""

import asyncio
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore
from asistente.infrastructure.wordpress.eventos import WordPressEventosRepository
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository
from asistente.interfaces.meta.http import create_app
from asistente.meta_container import MetaRuntime
from dobles_publicaciones import (
    CHARLA, MAESTRIA, SEMINARIO, CatalogoCaido, EventosCaidos, InstagramFalso, armar_servicio, catalogo, cerrar,
    evento, publicacion,
)
from helpers import RepoEventos

BASE = "https://prueba"
CLAVE = "clave-admin-suficientemente-larga"
VACIO = {"programas": [], "seminarios": [], "eventos": []}


@pytest.fixture
async def panel(tmp_path):
    from asistente.interfaces.admin import _fallos

    _fallos.clear()
    e = armar_servicio(tmp_path, instagram=InstagramFalso([publicacion(111, f"Abrimos {MAESTRIA}")]))
    url = f"sqlite+aiosqlite:///{tmp_path / 'pub.db'}"
    usuarios = AdminUsuarioStore(url)
    await usuarios.crear("admin", CLAVE, "admin")
    await usuarios.crear("editora", CLAVE + "-editora", "editor")
    await usuarios.close()
    abiertos = []

    def crear(con_servicio=True):
        async def noop():
            pass

        runtime = MetaRuntime(SimpleNamespace(start=noop, close=noop), SimpleNamespace(), {}, {}, SimpleNamespace(),
                              publicaciones=e.servicio) if con_servicio else None
        app = create_app(Settings(_env_file=None, admin_token="t" * 40, database_url=url), runtime)
        cliente = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)
        abiertos.append(cliente)
        return cliente

    yield SimpleNamespace(crear=crear, e=e)
    for c in abiertos:
        await c.aclose()
    await cerrar(e)


async def entrar(http, usuario="admin", clave=CLAVE):
    assert (await http.post("/admin/entrar", data={"usuario": usuario, "clave": clave})).status_code == 303
    pagina = await http.get("/admin/publicaciones")
    return re.search(r'name="csrf" value="([^"]+)"', pagina.text).group(1), pagina


def _mensaje_de(respuesta, clave):
    return parse_qs(urlparse(respuesta.headers["location"]).query)[clave][0]


async def _con_aviso(p):
    await p.e.servicio.buscar_nuevas()


# --- Lista -------------------------------------------------------------------------------------------


async def test_la_lista_sin_sesion_redirige_a_entrar(panel):
    async with panel.crear() as http:
        r = await http.get("/admin/publicaciones")
        assert r.status_code == 303 and r.headers["location"].endswith("/entrar")


@pytest.mark.parametrize("filtro,estado,aparece", [
    ("pendientes", "pendiente", True), ("pendientes", "preguntada", True), ("pendientes", "etiquetada", False),
    ("etiquetadas", "etiquetada", True), ("etiquetadas", "sin_vinculo", False),
    ("sin_vinculo", "sin_vinculo", True), ("sin_vinculo", "pendiente", False),
    ("inventado", "pendiente", True),  # un filtro desconocido vuelve a pendientes
])
async def test_la_lista_muestra_solo_las_publicaciones_del_filtro(panel, filtro, estado, aparece):
    await panel.e.store.insertar("777", epigrafe="Publicación de prueba", estado=estado)
    async with panel.crear() as http:
        await entrar(http)
        pagina = await http.get("/admin/publicaciones", params={"filtro": filtro})
        assert ("Publicación de prueba" in pagina.text) is aparece


async def test_la_lista_sin_publicaciones_dice_que_esta_vacia(panel):
    async with panel.crear() as http:
        _, pagina = await entrar(http)
        assert "No hay publicaciones en esta lista." in pagina.text and "Buscar nuevas ahora" in pagina.text


async def test_la_lista_muestra_el_ultimo_error_del_servicio(panel):
    panel.e.servicio.ultimo_error = "Instagram (http_401:190)"
    async with panel.crear() as http:
        _, pagina = await entrar(http)
        assert "Último problema: Instagram (http_401:190)" in pagina.text


async def test_la_lista_cuenta_cuantos_vinculos_tiene_cada_publicacion(panel):
    await panel.e.store.insertar("777", epigrafe="Con vínculos")
    await panel.e.store.guardar("777", {"programas": [1], "seminarios": [], "eventos": [50, 51]}, "ana")
    async with panel.crear() as http:
        await entrar(http)
        assert "programas: 1 · eventos: 2" in (await http.get("/admin/publicaciones", params={"filtro": "etiquetadas"})).text


async def test_sin_el_servicio_activo_la_lista_funciona_y_explica_que_no_hay_avisos(panel):
    await panel.e.store.insertar("777", epigrafe="Publicación de prueba")
    async with panel.crear(con_servicio=False) as http:
        _, pagina = await entrar(http)
        assert "Publicación de prueba" in pagina.text and "están apagados" in pagina.text and "Buscar nuevas ahora" not in pagina.text


async def test_el_rol_editor_puede_ver_la_lista(panel):
    async with panel.crear() as http:
        _, pagina = await entrar(http, "editora", CLAVE + "-editora")
        assert pagina.status_code == 200 and "Publicaciones" in pagina.text


# --- Buscar nuevas ahora -----------------------------------------------------------------------------


async def test_buscar_nuevas_sin_csrf_se_rechaza(panel):
    async with panel.crear() as http:
        await entrar(http)
        assert (await http.post("/admin/publicaciones/buscar", data={})).status_code == 403
    assert panel.e.instagram.pedidos == 0


async def test_buscar_nuevas_arranca_la_busqueda_en_segundo_plano_y_avisa_por_telegram(panel):
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/publicaciones/buscar", data={"csrf": csrf})
        assert "Buscando" in _mensaje_de(r, "aviso")
        await asyncio.gather(*panel.e.servicio._tareas)
    assert len(panel.e.telegram.mensajes) == 1


async def test_buscar_nuevas_con_una_busqueda_en_curso_dice_que_ya_hay_una(panel):
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        async with panel.e.servicio._en_curso:
            r = await http.post("/admin/publicaciones/buscar", data={"csrf": csrf})
        assert "Ya hay una búsqueda en curso" in _mensaje_de(r, "error")
    assert panel.e.instagram.pedidos == 0


async def test_buscar_nuevas_con_el_servicio_apagado_explica_como_activarlo(panel):
    async with panel.crear(con_servicio=False) as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/publicaciones/buscar", data={"csrf": csrf})
        assert "Vincular publicaciones" in _mensaje_de(r, "error")


# --- Editor ------------------------------------------------------------------------------------------


async def test_el_editor_muestra_tres_listas_con_buscador_y_marca_lo_ya_vinculado(panel):
    await panel.e.store.insertar("777", epigrafe="Una publicación")
    await panel.e.store.guardar("777", {"programas": [1], "seminarios": [], "eventos": [50]}, "ana")
    async with panel.crear() as http:
        await entrar(http)
        pagina = (await http.get("/admin/publicaciones/777")).text
        for lista in ("lista-programas", "lista-seminarios", "lista-eventos"):
            assert f'id="{lista}"' in pagina and f'data-filtrar="{lista}"' in pagina
        assert re.search(rf'name="programas" value="1" checked> {re.escape(MAESTRIA)}', pagina)
        assert re.search(rf'name="seminarios" value="3"> {re.escape(SEMINARIO)}', pagina)
        assert re.search(rf'name="eventos" value="50" checked> {re.escape(CHARLA)}', pagina)


async def test_el_editor_conserva_un_evento_vinculado_que_ya_no_figura_en_el_sitio(panel):
    await panel.e.store.insertar("777")
    await panel.e.store.guardar("777", {"programas": [], "seminarios": [], "eventos": [99]}, "ana")
    async with panel.crear() as http:
        await entrar(http)
        assert 'name="eventos" value="99" checked> #99 (ya no figura en el sitio)' in (await http.get("/admin/publicaciones/777")).text


async def test_el_editor_de_una_publicacion_desconocida_da_404(panel):
    async with panel.crear() as http:
        await entrar(http)
        assert (await http.get("/admin/publicaciones/999")).status_code == 404


async def test_el_editor_con_el_sitio_caido_avisa_y_muestra_los_vinculos_guardados(panel):
    panel.e.servicio.catalogo, panel.e.servicio.eventos = CatalogoCaido(), EventosCaidos()
    await panel.e.store.insertar("777")
    await panel.e.store.guardar("777", {"programas": [], "seminarios": [], "eventos": [99]}, "ana")
    async with panel.crear() as http:
        await entrar(http)
        pagina = (await http.get("/admin/publicaciones/777")).text
        assert "No se pudo leer el catálogo del sitio" in pagina and 'name="eventos" value="99" checked' in pagina


async def test_el_editor_con_un_enlace_de_instagram_lo_muestra_y_sin_enlace_no(panel):
    await panel.e.store.insertar("777", enlace="https://www.instagram.com/p/X/")
    await panel.e.store.insertar("888")
    async with panel.crear() as http:
        await entrar(http)
        assert "Ver publicación" in (await http.get("/admin/publicaciones/777")).text
        assert "Ver publicación" not in (await http.get("/admin/publicaciones/888")).text


async def test_el_editor_sin_el_servicio_activo_usa_el_catalogo_del_sitio(panel, monkeypatch):
    async def programas(self):
        return catalogo()._catalogo

    async def eventos(self, **kw):
        return [evento()]

    monkeypatch.setattr(WordPressProgramasRepository, "listar", programas)
    monkeypatch.setattr(WordPressEventosRepository, "listar", eventos)
    await panel.e.store.insertar("777")
    async with panel.crear(con_servicio=False) as http:
        csrf, _ = await entrar(http)
        assert f'value="50"> {CHARLA}' in (await http.get("/admin/publicaciones/777")).text
        r = await http.post("/admin/publicaciones/777", data={"csrf": csrf, "programas": "1", "eventos": "50"})
        assert _mensaje_de(r, "aviso") == "Guardada."
    assert (await panel.e.store.obtener("777"))["estado"] == "etiquetada" and panel.e.telegram.ediciones == []


# --- Guardar -----------------------------------------------------------------------------------------


def _form(csrf, **campos):
    pares = [("csrf", csrf)] + [(k, v) for k, valores in campos.items() for v in (valores if isinstance(valores, list) else [valores])]
    return {"content": urlencode(pares), "headers": {"content-type": "application/x-www-form-urlencoded"}}


async def test_guardar_con_tres_eventos_y_un_posgrado_guarda_los_cuatro_y_edita_el_aviso_de_telegram(panel):
    panel.e.servicio.eventos = RepoEventos([evento(50), evento(51, "Segunda"), evento(52, "Tercera")])
    await _con_aviso(panel)
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/publicaciones/111", **_form(csrf, programas="1", eventos=["50", "51", "52"]))
        assert _mensaje_de(r, "aviso") == "Guardada."
    fila = await panel.e.store.obtener("111")
    assert (fila["programas"], fila["eventos"], fila["estado"], fila["actualizado_por"]) == ([1], [50, 51, 52], "etiquetada", "admin")
    [(mensaje_id, texto, botones)] = panel.e.telegram.ediciones
    assert mensaje_id == 1001 and botones is None and f"✅ Vinculada por admin: {MAESTRIA}" in texto


async def test_guardar_con_un_seminario_y_ningun_otro_tipo_lo_etiqueta(panel):
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        await panel.e.store.insertar("777")
        await http.post("/admin/publicaciones/777", **_form(csrf, seminarios="3"))
    assert (await panel.e.store.obtener("777"))["seminarios"] == [3]


async def test_guardar_sin_ninguna_casilla_la_deja_sin_vinculo(panel):
    await panel.e.store.insertar("777")
    await panel.e.store.guardar("777", {"programas": [1], "seminarios": [], "eventos": []}, "ana")
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        await http.post("/admin/publicaciones/777", **_form(csrf))
    assert (await panel.e.store.obtener("777"))["estado"] == "sin_vinculo"


async def test_guardar_sin_aviso_previo_no_edita_telegram(panel):
    await panel.e.store.insertar("777")
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        await http.post("/admin/publicaciones/777", **_form(csrf, programas="1"))
    assert panel.e.telegram.ediciones == []


@pytest.mark.parametrize("campo,valor", [
    ("programas", "abc"), ("programas", "-1"), ("programas", "0"), ("programas", ""), ("programas", "999"),
    ("seminarios", "1"),  # existe, pero es un posgrado, no un seminario
    ("eventos", "12345678901"), ("eventos", "50.5"),
])
async def test_guardar_con_un_id_invalido_o_inexistente_no_guarda_nada(panel, campo, valor):
    await panel.e.store.insertar("777")
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/publicaciones/777", **_form(csrf, **{campo: valor}))
        assert "inválidas" in _mensaje_de(r, "error")
    assert (await panel.e.store.obtener("777"))["estado"] == "pendiente"


async def test_guardar_con_mas_de_50_elecciones_se_rechaza(panel):
    await panel.e.store.insertar("777")
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/publicaciones/777", **_form(csrf, eventos=["50"] * 51))
        assert "más de 50" in _mensaje_de(r, "error")


async def test_guardar_repitiendo_un_id_lo_guarda_una_sola_vez(panel):
    await panel.e.store.insertar("777")
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        await http.post("/admin/publicaciones/777", **_form(csrf, eventos=["50", "50"]))
    assert (await panel.e.store.obtener("777"))["eventos"] == [50]


async def test_guardar_sin_csrf_se_rechaza_y_no_cambia_nada(panel):
    await panel.e.store.insertar("777")
    async with panel.crear() as http:
        await entrar(http)
        assert (await http.post("/admin/publicaciones/777", data={"programas": "1"})).status_code == 403
        assert (await http.post("/admin/publicaciones/777", data={"csrf": "otro", "programas": "1"})).status_code == 403
    assert (await panel.e.store.obtener("777"))["estado"] == "pendiente"


async def test_guardar_una_publicacion_desconocida_da_404(panel):
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        assert (await http.post("/admin/publicaciones/999", **_form(csrf))).status_code == 404


async def test_guardar_con_el_sitio_caido_pide_probar_de_nuevo_sin_guardar(panel):
    panel.e.servicio.catalogo = CatalogoCaido()
    await panel.e.store.insertar("777")
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/publicaciones/777", **_form(csrf, programas="1"))
        assert "No se pudo leer el catálogo" in _mensaje_de(r, "error")
    assert (await panel.e.store.obtener("777"))["estado"] == "pendiente"


async def test_guardar_cuando_la_base_ya_no_acepta_el_cambio_informa_el_error(panel, monkeypatch):
    await panel.e.store.insertar("777")

    async def rechaza(self, *a, **kw):
        return False

    monkeypatch.setattr(type(panel.e.servicio.store), "guardar", rechaza)
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/publicaciones/777", **_form(csrf, programas="1"))
        assert _mensaje_de(r, "error") == "No se pudo guardar."


async def test_el_rol_editor_puede_guardar_vinculos(panel):
    await panel.e.store.insertar("777")
    async with panel.crear() as http:
        csrf, _ = await entrar(http, "editora", CLAVE + "-editora")
        r = await http.post("/admin/publicaciones/777", **_form(csrf, programas="1"))
        assert _mensaje_de(r, "aviso") == "Guardada."
    assert (await panel.e.store.obtener("777"))["actualizado_por"] == "editora"
