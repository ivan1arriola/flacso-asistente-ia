"""Pruebas de la configuración editable desde el panel de administración.

Valida:
- Almacenamiento en base (ConfiguracionStore) y registro de auditoría sin secretos.
- Configuración viva en caliente (ConfiguracionViva) con validación y prueba de Gemini.
- Confirmación explícita para activar envíos reales (meta_send_enabled).
- Permisos por rol (admin edita, editor solo consulta).
"""

import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from asistente.config import Settings
from asistente.infrastructure.meta.admin_usuarios import AdminUsuarioStore
from asistente.infrastructure.storage.configuracion import ConfiguracionStore
from asistente.interfaces.configuracion import ConfiguracionViva
from asistente.interfaces.meta.http import create_app

BASE = "https://prueba"
TOKEN = "token-admin-para-pruebas-de-configuracion"


class SondaEspia:
    """Registra llamadas a la sonda de Gemini y permite simular fallos."""

    def __init__(self, falla: bool = False) -> None:
        self.llamadas: list[tuple[str, str, str]] = []
        self.falla = falla

    async def __call__(self, clave: str, modelo: str, nivel: str) -> None:
        self.llamadas.append((clave, modelo, nivel))
        if self.falla:
            raise RuntimeError("API key inválida")


@pytest.fixture
async def app_con_config(tmp_path: Path):
    from asistente.interfaces.admin import _fallos

    _fallos.clear()
    url = f"sqlite+aiosqlite:///{tmp_path / 'config_test.db'}"

    users = AdminUsuarioStore(url)
    await users.crear("admin", "clave-admin-suficientemente-larga", "admin")
    await users.crear("editora", "clave-editora-suficientemente-larga", "editor")
    await users.close()

    base_settings = Settings(
        _env_file=None,
        admin_token=TOKEN,
        database_url=url,
        gemini_api_key="clave-original-gemini",
        gemini_model="gemini-3.5-flash-lite",
        gemini_thinking_level="minimal",
        meta_send_enabled=False,
        flacso_inquiries_token="token-inquiries-original",
    )

    store = ConfiguracionStore(url)
    sonda = SondaEspia()

    async def noop():
        pass

    dummy_runtime = SimpleNamespace(
        start=noop,
        close=noop,
        cuentas={},
        store=SimpleNamespace(recuentos=lambda: {}),
    )

    estado_app = SimpleNamespace()
    config_viva = ConfiguracionViva(
        estado_app,
        base_settings,
        store,
        sonda=sonda,
        construir=lambda s: dummy_runtime,
    )
    await config_viva.iniciar()

    app = create_app(base_settings, runtime=dummy_runtime, config=config_viva)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE) as http:
        yield http, config_viva, sonda

    await config_viva.cerrar()


async def login(http: httpx.AsyncClient, usuario: str = "admin", clave: str = "clave-admin-suficientemente-larga") -> str:
    r = await http.post("/admin/entrar", data={"usuario": usuario, "clave": clave})
    assert r.status_code == 303
    pagina = await http.get("/admin/configuracion")
    match = re.search(r'name="csrf" value="([^"]+)"', pagina.text) or re.search(
        r"name='csrf' value='([^']+)'", pagina.text
    )
    assert match is not None
    return match.group(1)


async def test_store_guarda_restaura_y_registra_historial_sin_secretos(tmp_path: Path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'store.db'}"
    store = ConfiguracionStore(url)

    await store.guardar({"gemini_model": "gemini-3.5-flash", "gemini_api_key": "clave-secreta"}, [], "admin")
    leidos = await store.leer()
    assert leidos["gemini_model"] == "gemini-3.5-flash"
    assert leidos["gemini_api_key"] == "clave-secreta"

    historial = await store.historial()
    assert len(historial) == 2
    # El historial nunca registra los valores secretos ni los textos, solo la variable y acción
    variables = {h["variable"] for h in historial}
    assert variables == {"gemini_model", "gemini_api_key"}
    for h in historial:
        assert h["usuario"] == "admin"
        assert h["accion"] == "cambio"
        assert "clave-secreta" not in str(h)
        assert "gemini-3.5-flash" not in str(h)

    # Restaurar al .env
    await store.guardar({}, ["gemini_model"], "admin")
    leidos2 = await store.leer()
    assert "gemini_model" not in leidos2
    assert "gemini_api_key" in leidos2

    historial2 = await store.historial()
    assert len(historial2) == 3
    assert historial2[0]["variable"] == "gemini_model"
    assert historial2[0]["accion"] == "restaurar"

    await store.close()


async def test_configuracion_viva_rechaza_variables_ajenas_y_caracteres_de_control(app_con_config):
    _, config_viva, _ = app_con_config

    error = await config_viva.aplicar({"DATABASE_URL": "otra"}, [], "admin")
    assert error is not None and "No se pueden cambiar desde el panel" in error

    error = await config_viva.aplicar({"gemini_model": "modelo\ncon\nsalto"}, [], "admin")
    assert error is not None and "saltos de línea" in error


async def test_configuracion_viva_sonda_gemini_rechaza_y_revierte_si_falla(app_con_config):
    _, config_viva, sonda = app_con_config
    sonda.falla = True

    error = await config_viva.aplicar({"gemini_model": "gemini-invalido"}, [], "admin")
    assert error is not None and "Gemini no aceptó la configuración" in error
    assert config_viva.efectivos.gemini_model == "gemini-3.5-flash-lite"
    assert "gemini_model" not in config_viva.ajustes


async def test_editor_solo_ve_lectura_y_no_puede_modificar(app_con_config):
    http, _, _ = app_con_config
    csrf = await login(http, "editora", "clave-editora-suficientemente-larga")

    # GET muestra aviso de solo lectura y no incluye el formulario de edición
    resp = await http.get("/admin/configuracion")
    assert resp.status_code == 200
    assert "Solo un usuario con rol admin puede cambiar la configuración" in resp.text
    assert '<form method="post" action="/admin/configuracion">' not in resp.text

    # POST directo de editora es 403
    resp_post = await http.post(
        "/admin/configuracion",
        data={"csrf": csrf, "v__gemini_model": "gemini-3.5-flash"},
    )
    assert resp_post.status_code == 403


async def test_admin_modifica_gemini_y_aplica_en_caliente(app_con_config):
    http, config_viva, sonda = app_con_config
    csrf = await login(http, "admin", "clave-admin-suficientemente-larga")

    resp_post = await http.post(
        "/admin/configuracion",
        data={
            "csrf": csrf,
            "v__gemini_model": "gemini-3.5-flash",
            "v__gemini_thinking_level": "low",
        },
        follow_redirects=False,
    )
    assert resp_post.status_code == 303
    assert "aviso=" in resp_post.headers["location"]

    # Se probó Gemini con la sonda antes de aplicar
    assert len(sonda.llamadas) > 0
    assert sonda.llamadas[-1][1] == "gemini-3.5-flash"
    assert sonda.llamadas[-1][2] == "low"

    # La configuración efectiva cambió sin reiniciar
    assert config_viva.efectivos.gemini_model == "gemini-3.5-flash"
    assert config_viva.efectivos.gemini_thinking_level == "low"
    assert config_viva.origen("gemini_model") == "panel"


async def test_activar_envios_reales_exige_confirmacion_explicita(app_con_config):
    http, config_viva, _ = app_con_config
    csrf = await login(http, "admin", "clave-admin-suficientemente-larga")

    # Intento 1: encender meta_send_enabled sin tildar la confirmación
    resp_sin_conf = await http.post(
        "/admin/configuracion",
        data={"csrf": csrf, "v__meta_send_enabled": "true"},
        follow_redirects=False,
    )
    assert resp_sin_conf.status_code == 303
    query = parse_qs(urlparse(resp_sin_conf.headers["location"]).query)
    assert "Para activar los envíos reales hay que marcar la confirmación" in query["error"][0]
    assert config_viva.efectivos.meta_send_enabled is False

    # Intento 2: encender meta_send_enabled con confirmación explícita
    resp_con_conf = await http.post(
        "/admin/configuracion",
        data={
            "csrf": csrf,
            "v__meta_send_enabled": "true",
            "confirmo_envios": "si",
        },
        follow_redirects=False,
    )
    assert resp_con_conf.status_code == 303
    assert config_viva.efectivos.meta_send_enabled is True
    assert config_viva.origen("meta_send_enabled") == "panel"

    # Al cargar la vista ahora aparece la alerta de envíos reales activos
    vista = await http.get("/admin/configuracion")
    assert "Envíos reales activados" in vista.text


async def test_restaurar_variable_vuelve_al_valor_del_env(app_con_config):
    http, config_viva, _ = app_con_config
    csrf = await login(http, "admin", "clave-admin-suficientemente-larga")

    # Primero cambiamos una variable
    await http.post(
        "/admin/configuracion",
        data={"csrf": csrf, "v__rate_limit_max_messages": "20"},
        follow_redirects=False,
    )
    assert config_viva.efectivos.rate_limit_max_messages == 20
    assert config_viva.origen("rate_limit_max_messages") == "panel"

    # Ahora marcamos para restaurar
    resp_rest = await http.post(
        "/admin/configuracion",
        data={"csrf": csrf, "restaurar__rate_limit_max_messages": "si"},
        follow_redirects=False,
    )
    assert resp_rest.status_code == 303
    assert config_viva.origen("rate_limit_max_messages") == ".env"
    assert config_viva.efectivos.rate_limit_max_messages == config_viva.base.rate_limit_max_messages



async def test_la_configuracion_separa_los_canales_y_anuncia_whatsapp_sin_campos(app_con_config):
    http, _, _ = app_con_config
    await login(http, "admin", "clave-admin-suficientemente-larga")
    pagina = (await http.get("/admin/configuracion")).text
    for grupo in ("Meta: datos comunes", "Instagram", "Facebook (Messenger)", "WhatsApp"):
        assert f"<legend>{grupo}</legend>" in pagina
    assert pagina.index("<legend>Instagram</legend>") < pagina.index("<legend>Facebook (Messenger)</legend>") \
        < pagina.index("<legend>WhatsApp</legend>")
    assert "En proceso" in pagina
    from asistente.config import EDITABLES

    assert not any("whatsapp" in k for k in EDITABLES)  # sin variables todavía
    assert EDITABLES["meta_instagram_enabled"].grupo == "Instagram"
    assert EDITABLES["meta_messenger_enabled"].grupo == "Facebook (Messenger)"

async def test_configuracion_organiza_secciones_en_paneles_desplegables(app_con_config):
    http, _, _ = app_con_config
    await login(http)
    pagina = await http.get('/admin/configuracion')
    assert '<details class="config-desplegable"' in pagina.text
    assert '<summary class="seccion-cabecera"' in pagina.text
    assert 'name="v__gemini_model"' in pagina.text
    assert 'Aplicar cambios' in pagina.text


async def test_iniciar_cuando_la_configuracion_es_invalida_arranca_sin_integracion(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'invalida.db'}"

    def construir(_):
        raise ValueError("Falta el token de Instagram para moderar.")

    estado_app = SimpleNamespace()
    config_viva = ConfiguracionViva(estado_app, Settings(_env_file=None, database_url=url),
                                    ConfiguracionStore(url), construir=construir)
    await config_viva.iniciar()
    try:
        assert estado_app.runtime is None
        assert estado_app.settings == config_viva.base
    finally:
        await config_viva.cerrar()
