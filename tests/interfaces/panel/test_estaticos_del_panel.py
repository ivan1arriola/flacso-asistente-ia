"""CSS y JS del panel: servidos desde el paquete, cacheados y presentes en la distribución."""

import re
import tomllib
from importlib import resources
from pathlib import Path

from asistente.interfaces import admin
from dobles_panel import entrar, fallos_limpios, panel  # noqa: F401

RAIZ = Path(__file__).resolve().parents[3]


def _recurso(nombre: str) -> str:
    return resources.files("asistente.interfaces").joinpath("static", nombre).read_text(encoding="utf-8")


async def test_estaticos_cuando_se_pide_el_css_lo_sirve_desde_el_paquete_con_cache(panel):
    async with panel.http(panel.app()) as http:
        r = await http.get("/admin/static/admin.css")
    assert r.status_code == 200 and r.text == _recurso("admin.css") and ":root" in r.text
    assert r.headers["content-type"].startswith("text/css")
    assert r.headers["cache-control"] == "public, max-age=60"
    assert "default-src 'self'" in r.headers["content-security-policy"]


async def test_estaticos_cuando_se_pide_el_js_lo_sirve_desde_el_paquete_con_cache(panel):
    async with panel.http(panel.app()) as http:
        r = await http.get("/admin/static/admin.js")
    assert r.status_code == 200 and r.text == _recurso("admin.js") and "use strict" in r.text
    assert r.headers["content-type"].startswith("application/javascript")
    assert r.headers["cache-control"] == "public, max-age=60"


async def test_estaticos_cuando_el_panel_esta_inactivo_responden_404(tmp_path):
    from dobles_panel import Panel

    p = Panel(f"sqlite+aiosqlite:///{tmp_path / 'vacio.db'}")
    try:
        async with p.http(p.app(admin_token="")) as http:
            for ruta in ("/admin/static/admin.css", "/admin/static/admin.js"):
                assert (await http.get(ruta)).status_code == 404
    finally:
        await p.cerrar()


async def test_estaticos_cuando_se_piden_varias_veces_se_leen_del_paquete_una_sola_vez(panel):
    admin._estatico.cache_clear()
    async with panel.http(panel.app()) as http:
        for _ in range(3):
            await http.get("/admin/static/admin.css")
    info = admin._estatico.cache_info()
    assert info.misses == 1 and info.hits == 2


def test_estaticos_cuando_se_declara_package_data_la_distribucion_incluye_el_css_y_el_js():
    config = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    patrones = config["tool"]["setuptools"]["package-data"]["asistente"]
    # setuptools resuelve estos patrones contra el paquete: tienen que alcanzar exactamente los estáticos.
    incluidos = {p.name for patron in patrones for p in (RAIZ / "src" / "asistente").glob(patron)}
    assert incluidos == {"admin.css", "admin.js"}
    assert config["tool"]["setuptools"]["packages"]["find"]["where"] == ["src"]


def test_cada_clase_del_chat_de_prueba_que_crea_el_js_tiene_estilo():
    """«Probar el chat» se veía como texto corrido: admin.js usaba clases chat-* que admin.css no definía."""
    estaticos = RAIZ / "src/asistente/interfaces/static"
    usadas = set(re.findall(r"chat-[a-z-]+", (estaticos / "admin.js").read_text(encoding="utf-8")))
    usadas -= {"chat-texto", "chat-reiniciar"}  # ids, no clases
    definidas = set(re.findall(r"\.(chat-[a-z-]+)", (estaticos / "admin.css").read_text(encoding="utf-8")))
    assert {"chat-ventana", "chat-burbuja", "chat-burbuja-persona", "chat-burbuja-bot"} <= usadas
    assert usadas <= definidas, f"sin estilo: {sorted(usadas - definidas)}"
