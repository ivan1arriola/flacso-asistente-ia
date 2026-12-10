"""Cliente de Graph para listar y buscar publicaciones de la cuenta de Instagram."""

import asyncio

import httpx
import pytest

from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.models import MetaCuenta, PublicacionMeta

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
