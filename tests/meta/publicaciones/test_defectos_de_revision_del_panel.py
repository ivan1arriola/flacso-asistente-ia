"""Defectos que encontró la revisión del bloque B en el panel de vínculos."""

from pathlib import Path

from asistente.interfaces.admin_vistas import estados_del_filtro
from test_panel_de_vinculos import _form, _mensaje_de, entrar, panel  # noqa: F401


async def test_guardar_cuando_un_programa_vinculado_salio_del_catalogo_lo_conserva(panel):
    await panel.e.store.insertar("777")
    await panel.e.store.guardar("777", {"programas": [99], "seminarios": [98], "eventos": []}, "ana")
    async with panel.crear() as http:
        csrf, _ = await entrar(http)
        pagina = (await http.get("/admin/publicaciones/777")).text
        assert 'name="programas" value="99" checked> #99 (ya no figura en el sitio)' in pagina
        r = await http.post("/admin/publicaciones/777", **_form(csrf, programas="99", seminarios="98"))
        assert _mensaje_de(r, "aviso") == "Guardada."
    fila = await panel.e.store.obtener("777")
    assert (fila["programas"], fila["seminarios"]) == ([99], [98])


async def test_lista_cuando_hay_mas_de_200_pendientes_muestra_igual_las_etiquetadas_viejas(panel):
    await panel.e.store.insertar("viejo", epigrafe="Etiquetada vieja", estado="etiquetada")
    for i in range(205):
        await panel.e.store.insertar(f"p{i}", estado="pendiente")
    async with panel.crear() as http:
        await entrar(http)
        pagina = await http.get("/admin/publicaciones", params={"filtro": "etiquetadas"})
        assert "Etiquetada vieja" in pagina.text


async def test_listar_con_varios_estados_filtra_antes_del_limite(panel):
    await panel.e.store.insertar("viejo", estado="etiquetada")
    for i in range(3):
        await panel.e.store.insertar(f"p{i}", estado="pendiente")
    assert [f["publicacion_id"] for f in await panel.e.store.listar(("etiquetada", "sin_vinculo"), limite=2)] == ["viejo"]
    assert estados_del_filtro("pendientes") == ("pendiente", "avisando", "preguntada")


def test_css_cuando_una_casilla_esta_oculta_no_se_muestra():
    css = (Path(__file__).resolve().parents[3] / "src/asistente/interfaces/static/admin.css").read_text(encoding="utf-8")
    assert "label.casilla[hidden]" in css and "display: none" in css.split("label.casilla[hidden]")[1].split("}")[0]
