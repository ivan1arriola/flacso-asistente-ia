"""Dobles de WordPress: transporte HTTP falso, relojes inyectables y base SQLite temporal."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from asistente.infrastructure.wordpress.api import WordPressApi

URL = "https://flacso.edu.uy"


class Sitio:
    """Transporte falso: cuenta los pedidos y responde según su estado o su `manejador`."""

    def __init__(self) -> None:
        self.pedidos: list[httpx.Request] = []
        self.caido = False
        self.cuerpo: object = {"version": 1}
        self.estado = 200
        self.headers: dict[str, str] = {}
        self.manejador = None  # si se asigna, reemplaza todo lo anterior

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.pedidos.append(request)
        if self.manejador:
            return self.manejador(request)
        if self.caido:
            return httpx.Response(503)
        return httpx.Response(self.estado, json=self.cuerpo, headers=self.headers)


@dataclass
class Relojes:
    monotonico: float = 1000.0
    pared: datetime = field(default_factory=lambda: datetime(2026, 11, 20, 12, 0, tzinfo=UTC))

    def avanzar(self, segundos: float) -> None:
        self.monotonico += segundos
        self.pared += timedelta(seconds=segundos)


@pytest.fixture
def sitio() -> Sitio:
    return Sitio()


@pytest.fixture
def relojes() -> Relojes:
    return Relojes()


@pytest.fixture
def url_db(tmp_path) -> str:
    return f"sqlite+aiosqlite:///{tmp_path / 'wp.db'}"


@pytest.fixture
async def crear_api(sitio, relojes):
    """Fábrica de WordPressApi sobre el sitio falso; las cierra todas al terminar."""
    creadas: list[WordPressApi] = []

    def crear(database_url: str = "", **extra) -> WordPressApi:
        http = httpx.AsyncClient(base_url=URL, transport=httpx.MockTransport(sitio))
        api = WordPressApi(
            URL, http=http, reloj=lambda: relojes.monotonico, ahora=lambda: relojes.pared,
            database_url=database_url, **extra,
        )
        creadas.append(api)
        return api

    yield crear
    for api in creadas:
        await api.close()
