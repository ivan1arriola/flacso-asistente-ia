"""Atribución del chat al anuncio de origen: resolución por Graph y persistencia por conversación."""

import httpx
import pytest

from asistente.infrastructure.meta.anuncios import ResolutorAnuncios
from asistente.infrastructure.meta.models import AnuncioMeta
from asistente.infrastructure.meta.store import MetaEventStore


def _resolutor(manejador, token="tok") -> ResolutorAnuncios:
    http = httpx.AsyncClient(transport=httpx.MockTransport(manejador))
    return ResolutorAnuncios(token, "v26.0", http=http)


async def test_resuelve_nombre_conjunto_y_campana_y_cachea():
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return httpx.Response(200, json={
            "id": "1", "name": "Carrusel- DG", "adset": {"name": "Seguidores DG"},
            "campaign": {"name": "Seguidores Instagram 10/11"},
        })

    r = _resolutor(manejador)
    anuncio = await r.resolver("1")
    assert anuncio == AnuncioMeta("1", "Carrusel- DG", "Seguidores DG", "Seguidores Instagram 10/11")
    assert pedidos[0].url.params["fields"] == "name,adset{name},campaign{name}"
    assert pedidos[0].headers["authorization"] == "Bearer tok"
    await r.resolver("1")
    assert len(pedidos) == 1


async def test_sin_token_o_con_error_devuelve_solo_el_id():
    assert await _resolutor(lambda r: httpx.Response(200, json={}), token="").resolver("2") == AnuncioMeta("2")
    assert await _resolutor(lambda r: httpx.Response(403, json={"error": {}})).resolver("3") == AnuncioMeta("3")

    def cae(request):
        raise httpx.ConnectError("sin red")

    assert await _resolutor(cae).resolver("4") == AnuncioMeta("4")


async def test_la_bandeja_recuerda_el_anuncio_de_la_conversacion(tmp_path):
    store = MetaEventStore(f"sqlite+aiosqlite:///{tmp_path}/m.db")
    try:
        assert await store.anuncio_de("messenger:p:u") is None
        await store.guardar_anuncio("messenger:p:u", AnuncioMeta("1", "A", "S", "C"))
        await store.guardar_anuncio("messenger:p:u", AnuncioMeta("2", "B", "S2", "C2"))
        assert await store.anuncio_de("messenger:p:u") == AnuncioMeta("2", "B", "S2", "C2")
        assert await store.anuncio_de("messenger:p:otro") is None
    finally:
        await store.close()


# --- Barrido diario: publicaciones de los anuncios activos de la cuenta publicitaria ----------------


def _listador(manejador, secreto=""):
    http = httpx.AsyncClient(transport=httpx.MockTransport(manejador))
    return ResolutorAnuncios("tok", "v26.0", secreto, http=http, cuenta_publicitaria="act_9")


def _anuncio(post, body="", creado="2026-12-01T10:00:00+0000"):
    return {"created_time": creado, "creative": {"effective_object_story_id": post, "body": body}}


async def test_listar_publicaciones_de_anuncios_pide_los_activos_y_no_repite_la_misma_publicacion():
    pedidos = []
    paginas = iter([
        {"data": [_anuncio("pg_1", "DEPPI"), _anuncio("pg_1", "otra variante"), {"creative": {}}],
         "paging": {"cursors": {"after": "A"}, "next": "u"}},
        {"data": [_anuncio("pg_2")], "paging": {"cursors": {"after": "B"}}},
    ])

    def manejador(request):
        pedidos.append(request)
        return httpx.Response(200, json=next(paginas))

    lista, codigo = await _listador(manejador, "sec").listar_publicaciones()
    assert codigo == "" and [(p.id, p.titulo, p.fecha) for p in lista] == [
        ("pg_1", "DEPPI", "2026-12-01T10:00:00+0000"), ("pg_2", "", "2026-12-01T10:00:00+0000")]
    assert pedidos[0].url.path == "/v26.0/act_9/ads"
    assert pedidos[0].url.params["effective_status"] == '["ACTIVE"]'
    assert "effective_object_story_id" in pedidos[0].url.params["fields"]
    assert "appsecret_proof" in pedidos[0].url.params and pedidos[1].url.params["after"] == "A"


@pytest.mark.parametrize(("respuesta", "codigo"), [
    (httpx.Response(403, json={"error": {"code": 200}}), "http_403:200"),
    (httpx.Response(500, text="no json"), "http_500"),
    (httpx.Response(200, text="no json"), "respuesta_invalida"),
])
async def test_listar_publicaciones_de_anuncios_informa_el_error(respuesta, codigo):
    assert await _listador(lambda request: respuesta).listar_publicaciones() == ([], codigo)


@pytest.mark.parametrize(("error", "codigo"), [
    (httpx.ReadTimeout("lento"), "timeout"), (httpx.ConnectError("caído"), "error_transporte"),
])
async def test_listar_publicaciones_de_anuncios_ante_fallas_de_red(error, codigo):
    def manejador(request):
        raise error

    assert await _listador(manejador).listar_publicaciones() == ([], codigo)
