"""Caché y vencimiento máximo ante fallas en WordPressApi."""

import httpx
import pytest

from asistente.domain.ports import FuenteNoDisponible
from asistente.infrastructure.wordpress.api import WordPressApi


class Reloj:
    def __init__(self, inicial: float = 1000.0) -> None:
        self.ahora = inicial

    def __call__(self) -> float:
        return self.ahora


def _cliente(manejador) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url="https://flacso.edu.uy",
        transport=httpx.MockTransport(manejador),
    )


async def test_sirve_copia_reciente_ante_falla():
    reloj = Reloj()
    fallar = False

    def manejador(request: httpx.Request) -> httpx.Response:
        if fallar:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    api = WordPressApi(
        "https://flacso.edu.uy",
        http=_cliente(manejador),
        ttl_segundos=300,
        reloj=reloj,
        max_stale_segundos=3600,
    )
    assert await api.get_json("/wp-json/flacso/v1/catalogo") == {"ok": True}

    reloj.ahora += 600
    fallar = True
    assert await api.get_json("/wp-json/flacso/v1/catalogo") == {"ok": True}


async def test_copia_mas_vieja_que_el_maximo_lanza_fuente_no_disponible():
    reloj = Reloj()
    fallar = False

    def manejador(request: httpx.Request) -> httpx.Response:
        if fallar:
            return httpx.Response(500)
        return httpx.Response(200, json={"ok": True})

    api = WordPressApi(
        "https://flacso.edu.uy",
        http=_cliente(manejador),
        ttl_segundos=300,
        reloj=reloj,
        max_stale_segundos=3600,
    )
    assert await api.get_json("/wp-json/flacso/v1/catalogo") == {"ok": True}

    reloj.ahora += 3601
    fallar = True
    with pytest.raises(FuenteNoDisponible):
        await api.get_json("/wp-json/flacso/v1/catalogo")


async def test_sin_copia_lanza_fuente_no_disponible():
    def manejador(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502)

    api = WordPressApi("https://flacso.edu.uy", http=_cliente(manejador))
    with pytest.raises(FuenteNoDisponible):
        await api.get_json("/wp-json/flacso/v1/catalogo")


async def test_con_sitio_sano_refresca_pasado_el_ttl_y_404_devuelve_none():
    reloj = Reloj()
    llamadas = 0

    def manejador(request: httpx.Request) -> httpx.Response:
        nonlocal llamadas
        llamadas += 1
        if request.url.path.endswith("/no-existe"):
            return httpx.Response(404)
        return httpx.Response(200, json={"version": llamadas})

    api = WordPressApi(
        "https://flacso.edu.uy",
        http=_cliente(manejador),
        ttl_segundos=300,
        reloj=reloj,
    )
    assert await api.get_json("/wp-json/flacso/v1/catalogo") == {"version": 1}
    reloj.ahora += 100
    assert await api.get_json("/wp-json/flacso/v1/catalogo") == {"version": 1}
    assert llamadas == 1

    reloj.ahora += 250
    assert await api.get_json("/wp-json/flacso/v1/catalogo") == {"version": 2}
    assert llamadas == 2

    assert await api.get_json("/wp-json/flacso/v1/no-existe") is None
