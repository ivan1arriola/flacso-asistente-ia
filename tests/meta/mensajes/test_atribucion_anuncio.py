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
