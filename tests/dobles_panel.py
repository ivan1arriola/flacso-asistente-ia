"""Dobles y fixtures compartidos de los tests del panel: usuarios en SQLite, fábrica de apps y clientes HTTP."""

import re
from types import SimpleNamespace

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore
from asistente.interfaces import admin
from asistente.interfaces.meta.http import create_app

BASE = "https://prueba"
TOKEN = "token-legado-de-prueba-con-mas-de-32-caracteres"
CLAVE_ADMIN = "clave-admin-suficientemente-larga"
CLAVE_EDITORA = "clave-editora-suficientemente-larga"


@pytest.fixture(autouse=True)
def fallos_limpios():
    admin._fallos.clear()
    yield
    admin._fallos.clear()


class Panel:
    """Fábrica de apps con la base temporal y dos usuarios (admin y editora); cierra todo al terminar."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.apps: list = []
        self.clientes: list = []

    def app(self, runtime=None, config=None, **ajustes):
        base = dict(_env_file=None, admin_token=TOKEN, database_url=self.url)
        app = create_app(Settings(**{**base, **ajustes}), runtime, config)
        self.apps.append(app)
        return app

    def http(self, app, ip: str = "127.0.0.1", base: str = BASE) -> httpx.AsyncClient:
        cliente = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 12345)), base_url=base)
        self.clientes.append(cliente)
        return cliente

    async def cerrar(self) -> None:
        for cliente in self.clientes:
            await cliente.aclose()
        for app in self.apps:
            for nombre in ("admin_usuarios", "admin_disparadores", "admin_eventos", "admin_comentarios",
                           "admin_moderacion", "admin_vinculos"):
                if (recurso := getattr(app.state, nombre, None)) is not None:
                    await recurso.close()


@pytest.fixture
async def panel(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'panel.db'}"
    usuarios = AdminUsuarioStore(url)
    await usuarios.crear("admin", CLAVE_ADMIN, "admin")
    await usuarios.crear("editora", CLAVE_EDITORA, "editor")
    await usuarios.close()
    p = Panel(url)
    yield p
    await p.cerrar()


def csrf_de(html: str) -> str:
    return re.search(r"""name=['"]csrf['"] value=['"]([^'"]+)['"]""", html).group(1)


async def entrar(http, usuario: str = "admin", clave: str = CLAVE_ADMIN) -> str:
    """Inicia sesión y devuelve el token CSRF de una pantalla con formularios."""
    r = await http.post("/admin/entrar", data={"usuario": usuario, "clave": clave})
    assert r.status_code == 303
    return csrf_de((await http.get("/admin/palabras")).text)


async def sin_hacer():
    pass


def runtime_vacio(**extra):
    return SimpleNamespace(start=sin_hacer, close=sin_hacer, cuentas={}, store=SimpleNamespace(recuentos=sin_hacer), **extra)
