"""Elegir la publicación desde las de la cuenta de Instagram, en vez de pegar un ID."""

import asyncio
import re
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore
from asistente.infrastructure.meta.client import MetaClient, calcular_appsecret_proof
from asistente.infrastructure.meta.comentarios import DisparadorStore
from asistente.infrastructure.meta.models import MetaCuenta, PublicacionMeta
from asistente.interfaces.meta.http import create_app

BASE = "https://prueba"
CUENTA = MetaCuenta("instagram", "17841400000000000", "token-ficticio", "", "", "v25.0")

PUBLICACIONES = [
    PublicacionMeta("17900000000000001", "¿Cómo seguir construyendo\nmejores respuestas para las infancias?",
                    "https://www.instagram.com/p/DbrFaraFCeJ/", "CAROUSEL_ALBUM", "2026-08-05T12:00:00+0000"),
    PublicacionMeta("17900000000000002", "Seminarios Noviembre 2026",
                    "https://www.instagram.com/p/DexvXg_lk5d/", "IMAGE", "2026-10-21T15:00:00+0000"),
]


# --- Cliente de la API ------------------------------------------------------------------------------


def _cliente(manejador):
    return MetaClient(CUENTA, httpx.AsyncClient(transport=httpx.MockTransport(manejador)))


async def test_busca_media_por_id_y_cachea_por_cuenta():
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        assert request.url.path == '/v25.0/17900000000000001'
        assert dict(request.url.params) == {'fields': 'caption,permalink'}
        return httpx.Response(200, json={'caption': 'Diploma', 'permalink': PUBLICACIONES[0].permalink})

    primero = _cliente(manejador)
    segundo = MetaClient(
        MetaCuenta('instagram', '17841400000000002', 'otro-token', '', '', 'v25.0'), primero._http,
    )
    media_id = PUBLICACIONES[0].id
    publicacion = await primero.obtener_publicacion(media_id)
    assert publicacion.titulo == 'Diploma'
    assert await primero.obtener_publicacion(media_id) == publicacion
    assert await segundo.obtener_publicacion(media_id) == publicacion
    assert len(pedidos) == 2
    assert pedidos[0].headers['Authorization'] != pedidos[1].headers['Authorization']


async def test_lookup_graph_cuando_la_peticion_se_cuelga_corta_y_cachea_el_fallo():
    pedidos = []

    async def manejador(request):
        pedidos.append(request)
        await asyncio.Event().wait()

    cliente = _cliente(manejador)
    async with asyncio.timeout(3.5):
        assert await cliente.obtener_publicacion(PUBLICACIONES[0].id) is None
        assert await cliente.obtener_publicacion(PUBLICACIONES[0].id) is None
    assert len(pedidos) == 1


async def test_lista_las_publicaciones_siguiendo_los_cursores():
    pedidos = []

    def manejador(request: httpx.Request):
        pedidos.append(request)
        assert request.url.host == "graph.instagram.com"
        assert request.url.path == "/v25.0/17841400000000000/media"
        assert request.headers["authorization"] == "Bearer token-ficticio"
        if "after" not in request.url.params:
            return httpx.Response(200, json={
                "data": [{"id": "1", "caption": "Uno", "permalink": "https://i/p/A/", "timestamp": "2026-01-01T00:00:00+0000",
                          "media_type": "IMAGE"}],
                "paging": {"cursors": {"after": "CURSOR"}, "next": "https://graph.instagram.com/siguiente"},
            })
        return httpx.Response(200, json={"data": [{"id": "2", "permalink": "https://i/p/B/"}, {"sin_id": True}],
                                         "paging": {"cursors": {"after": "FIN"}}})

    lista, error = await _cliente(manejador).listar_publicaciones()
    assert error == "" and [p.id for p in lista] == ["1", "2"]
    assert lista[0].titulo == "Uno" and lista[1].titulo == ""
    assert pedidos[0].url.params["fields"] == "id,caption,permalink,timestamp,media_type"
    assert pedidos[1].url.params["after"] == "CURSOR" and len(pedidos) == 2  # la segunda página no tiene «next»


async def test_si_meta_rechaza_un_campo_se_reintenta_con_menos():
    campos = []

    def manejador(request: httpx.Request):
        campos.append(request.url.params["fields"])
        if "media_type" in campos[-1] or "caption" in campos[-1]:
            return httpx.Response(400, json={"error": {"code": 100, "message": "campo"}})
        return httpx.Response(200, json={"data": [{"id": "1", "permalink": "https://i/p/A/"}]})

    lista, error = await _cliente(manejador).listar_publicaciones()
    assert error == "" and [p.id for p in lista] == ["1"]
    assert campos == ["id,caption,permalink,timestamp,media_type", "id,caption,permalink,timestamp", "id,permalink"]


@pytest.mark.parametrize("respuesta,codigo", [
    (httpx.Response(401, json={"error": {"code": 190}}), "http_401:190"),
    (httpx.Response(500), "http_500"),
    (httpx.Response(200, content=b"no es json"), "respuesta_invalida"),
])
async def test_los_errores_se_informan_con_un_codigo_sin_reintentar_a_ciegas(respuesta, codigo):
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return respuesta

    lista, error = await _cliente(manejador).listar_publicaciones()
    assert lista == [] and error == codigo and len(pedidos) == 1


# --- Panel ------------------------------------------------------------------------------------------


@pytest.fixture
async def panel(tmp_path, monkeypatch):
    from asistente.interfaces.admin import _fallos

    _fallos.clear()
    llamadas = []

    async def falsa(self, paginas=3, por_pagina=50):
        llamadas.append(self.cuenta.account_id)
        return list(PUBLICACIONES), ""

    monkeypatch.setattr(MetaClient, "listar_publicaciones", falsa)
    url = f"sqlite+aiosqlite:///{tmp_path / 'p.db'}"
    users = AdminUsuarioStore(url)
    await users.crear("admin", "clave-admin-suficientemente-larga", "admin")
    await users.close()

    def crear(**cambios):
        base = dict(_env_file=None, admin_token="t" * 40, database_url=url,
                    meta_instagram_account_id="17841400000000000", meta_instagram_access_token="token-ficticio",
                    meta_graph_api_version="v25.0")
        app = create_app(Settings(**{**base, **cambios}), None)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE)

    yield crear, url, llamadas


async def entrar(http):
    assert (await http.post("/admin/entrar", data={"usuario": "admin", "clave": "clave-admin-suficientemente-larga"})
            ).status_code == 303
    pagina = await http.get("/admin/palabras")
    return re.search(r'name="csrf" value="([^"]+)"', pagina.text).group(1), pagina


async def test_el_buscador_filtra_por_epigrafe_y_devuelve_el_id_y_el_enlace(panel):
    crear, _, llamadas = panel
    async with crear() as http:
        await entrar(http)
        todas = (await http.get("/admin/api/publicaciones")).json()["publicaciones"]
        assert [p["id"] for p in todas] == ["17900000000000001", "17900000000000002"]
        assert todas[0]["titulo"] == "¿Cómo seguir construyendo mejores respuestas para las infancias?"  # sin saltos de línea
        assert todas[0]["fecha"] == "2026-08-05" and todas[0]["enlace"].endswith("/DbrFaraFCeJ/")
        solo = (await http.get("/admin/api/publicaciones", params={"q": "SEMINARIOS"})).json()["publicaciones"]
        assert [p["id"] for p in solo] == ["17900000000000002"]
        por_codigo = (await http.get("/admin/api/publicaciones", params={"q": "dbrfara"})).json()["publicaciones"]
        assert [p["id"] for p in por_codigo] == ["17900000000000001"]
    assert len(llamadas) == 1  # la caché evita volver a pedirle a Instagram en cada tecla


async def test_exige_sesion(panel):
    crear, _, llamadas = panel
    async with crear() as http:
        assert (await http.get("/admin/api/publicaciones")).status_code == 303
    assert llamadas == []


async def test_sin_credenciales_de_instagram_explica_que_hay_que_cargarlas(panel):
    crear, _, llamadas = panel
    async with crear(meta_instagram_access_token="") as http:
        await entrar(http)
        datos = (await http.get("/admin/api/publicaciones")).json()
        assert datos["publicaciones"] == [] and "Configuración" in datos["error"]
    assert llamadas == []


async def test_si_instagram_falla_se_avisa_sin_romper_la_pantalla(panel, monkeypatch):
    crear, _, _ = panel

    async def falla(self, paginas=3, por_pagina=50):
        return [], "http_401:190"

    monkeypatch.setattr(MetaClient, "listar_publicaciones", falla)
    async with crear() as http:
        csrf, pagina = await entrar(http)
        assert pagina.status_code == 200 and 'id="buscar-publicacion"' in pagina.text
        datos = (await http.get("/admin/api/publicaciones")).json()
        assert "http_401:190" in datos["error"] and "token" in datos["error"]
        assert "token-ficticio" not in str(datos)


@pytest.mark.parametrize("valor", [
    "https://www.instagram.com/p/DbrFaraFCeJ/?img_index=1",
    "instagram.com/p/DbrFaraFCeJ",
    "DbrFaraFCeJ",
    "17900000000000001",
])
async def test_se_guarda_con_el_id_numerico_aunque_se_pegue_el_enlace_o_el_codigo(panel, valor):
    crear, url, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http)
        r = await http.post("/admin/palabras/guardar", data={
            "csrf": csrf, "id": "inau", "palabras": "", "respuesta": "elegir_programa",
            "objetivo": "Maestría A; Diploma B", "publicacion": valor,
        })
        assert "Guardada" in r.headers["location"], r.headers["location"]
    store = DisparadorStore(url)
    [d] = await store.listar()
    assert d.publicacion == "17900000000000001"
    await store.close()


async def test_una_publicacion_que_no_es_de_la_cuenta_no_se_guarda(panel):
    crear, url, _ = panel
    async with crear() as http:
        csrf, _ = await entrar(http)
        for valor in ("https://www.instagram.com/p/OtraCosa123/", "no es nada"):
            r = await http.post("/admin/palabras/guardar", data={
                "csrf": csrf, "id": "x", "palabras": "info", "respuesta": "eventos", "publicacion": valor,
            })
            error = parse_qs(urlparse(r.headers["location"]).query)["error"][0]
            assert "No encontré esa publicación" in error, valor
    store = DisparadorStore(url)
    assert await store.listar() == []
    await store.close()


async def test_la_tabla_muestra_el_epigrafe_de_la_publicacion_y_no_solo_el_id(panel):
    crear, url, _ = panel
    store = DisparadorStore(url)
    from asistente.domain.comentarios import Disparador

    await store.guardar(Disparador("a", ("info",), "eventos", {}, "17900000000000002"))
    await store.guardar(Disparador("b", ("info",), "eventos", {}, "99999"))  # ya no figura entre las recientes
    await store.close()
    async with crear() as http:
        _, pagina = await entrar(http)
        assert "Seminarios Noviembre 2026 (2026-10-21)" in pagina.text
        assert "ID 17900000000000002" in pagina.text and ">99999<" in pagina.text


async def test_la_pantalla_trae_el_buscador_y_su_script(panel):
    crear, _, _ = panel
    async with crear() as http:
        _, pagina = await entrar(http)
        assert 'id="buscar-publicacion"' in pagina.text and 'id="lista-publicaciones"' in pagina.text
        js = (await http.get("/admin/static/admin.js")).text
        assert "/admin/api/publicaciones" in js


async def test_el_buscador_del_panel_pasa_el_secreto_de_instagram_al_cliente(panel, monkeypatch):
    crear, _, _ = panel
    cuentas = []

    async def espia(self, paginas=3, por_pagina=50):
        cuentas.append(self.cuenta)
        return list(PUBLICACIONES), ""

    monkeypatch.setattr(MetaClient, "listar_publicaciones", espia)
    async with crear(meta_instagram_app_secret="sec-panel-ig") as http:
        await entrar(http)
        resp = await http.get("/admin/api/publicaciones")
        assert resp.status_code == 200
    assert len(cuentas) == 1
    assert cuentas[0].app_secret == "sec-panel-ig"
    assert calcular_appsecret_proof(cuentas[0].access_token, cuentas[0].app_secret) != ""
