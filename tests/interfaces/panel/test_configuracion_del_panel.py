"""Configuración editable: almacén, configuración viva, Zona de riesgo, secciones y permisos por rol."""

import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from pydantic import SecretStr

from asistente.config import EDITABLES, RIESGO, Settings
from asistente.infrastructure.storage.configuracion import ConfiguracionStore
from asistente.interfaces.configuracion import ConfiguracionViva
from dobles_panel import (  # noqa: F401
    CLAVE_EDITORA, TOKEN, csrf_de, entrar, fallos_limpios, panel, runtime_vacio,
)

TOKEN_CONSULTAS = "token-consultas-original-de-32-o-mas-caracteres"
CLAVE_GEMINI = "clave-original-gemini"


class SondaEspia:
    def __init__(self, falla: bool = False) -> None:
        self.llamadas: list[tuple[str, str, str]] = []
        self.falla = falla

    async def __call__(self, clave: str, modelo: str, nivel: str) -> None:
        self.llamadas.append((clave, modelo, nivel))
        if self.falla:
            raise RuntimeError("API key inválida")


class RuntimeFalso:
    """Integración de mentira que anota si arrancó o se cerró, y puede fallar al arrancar."""

    def __init__(self, falla_al_arrancar: bool = False) -> None:
        self.arrancado = self.cerrado = False
        self.falla_al_arrancar = falla_al_arrancar
        self.cuentas = {}
        self.store = SimpleNamespace()

    async def detener_consumidores(self):
        self.consumidores_detenidos = True

    async def start(self):
        if self.falla_al_arrancar:
            raise RuntimeError("no arranca")
        self.arrancado = True

    async def close(self):
        self.cerrado = True


@pytest.fixture
async def config_panel(panel):
    base = Settings(
        _env_file=None, admin_token=TOKEN, database_url=panel.url, gemini_api_key=CLAVE_GEMINI,
        gemini_model="gemini-3.5-flash-lite", gemini_thinking_level="minimal", meta_send_enabled=False,
        flacso_inquiries_token=TOKEN_CONSULTAS,
    )
    sonda = SondaEspia()
    runtimes: list[RuntimeFalso] = []

    def construir(_):
        runtimes.append(RuntimeFalso())
        return runtimes[-1]

    config = ConfiguracionViva(SimpleNamespace(), base, ConfiguracionStore(panel.url), sonda=sonda, construir=construir)
    await config.iniciar()
    app = panel.app(runtime=runtimes[0], config=config)
    app.state.settings = base
    http = panel.http(app)
    yield SimpleNamespace(http=http, config=config, sonda=sonda, runtimes=runtimes, panel=panel)
    await config.cerrar()


def _query(r) -> dict:
    return parse_qs(urlparse(r.headers["location"]).query)


async def _csrf_config(http, usuario="admin", clave=None):
    from dobles_panel import CLAVE_ADMIN

    await entrar(http, usuario, clave or CLAVE_ADMIN)
    return csrf_de((await http.get("/admin/configuracion")).text)


# --- Almacén -----------------------------------------------------------------------------------------


async def test_almacen_cuando_guarda_y_restaura_registra_el_historial_sin_secretos(tmp_path: Path):
    store = ConfiguracionStore(f"sqlite+aiosqlite:///{tmp_path / 'store.db'}")
    await store.guardar({"gemini_model": "gemini-3.5-flash", "gemini_api_key": "clave-secreta"}, [], "admin")
    leidos = await store.leer()
    assert leidos["gemini_model"] == "gemini-3.5-flash" and leidos["gemini_api_key"] == "clave-secreta"
    historial = await store.historial()
    assert {h["variable"] for h in historial} == {"gemini_model", "gemini_api_key"}
    for h in historial:
        assert h["usuario"] == "admin" and h["accion"] == "cambio"
        assert "clave-secreta" not in str(h) and "gemini-3.5-flash" not in str(h)
    await store.guardar({}, ["gemini_model"], "admin")
    assert "gemini_model" not in await store.leer() and "gemini_api_key" in await store.leer()
    historial = await store.historial()
    assert len(historial) == 3 and historial[0]["accion"] == "restaurar" and historial[0]["variable"] == "gemini_model"
    await store.close()


# --- ConfiguracionViva.aplicar -----------------------------------------------------------------------


async def test_aplicar_cuando_la_variable_no_es_editable_la_rechaza(config_panel):
    error = await config_panel.config.aplicar({"DATABASE_URL": "otra"}, [], "admin")
    assert "No se pueden cambiar desde el panel" in error


async def test_aplicar_cuando_el_valor_tiene_saltos_de_linea_lo_rechaza(config_panel):
    assert "saltos de línea" in await config_panel.config.aplicar({"gemini_model": "a\nb"}, [], "admin")


async def test_aplicar_cuando_no_hay_cambios_lo_dice(config_panel):
    assert await config_panel.config.aplicar({}, [], "admin") == "No hay cambios para aplicar."


async def test_aplicar_cuando_el_valor_es_invalido_nombra_la_variable_sin_su_valor(config_panel):
    error = await config_panel.config.aplicar({"gemini_thinking_level": "enorme"}, [], "admin")
    assert error == "Valor inválido en: gemini_thinking_level."


async def test_aplicar_cuando_es_produccion_con_problemas_rechaza_el_cambio(panel):
    base = Settings(_env_file=None, entorno="produccion", database_url=panel.url, gemini_api_key="k")
    config = ConfiguracionViva(SimpleNamespace(), base, ConfiguracionStore(panel.url), construir=lambda s: None)
    try:
        error = await config.aplicar({"gemini_model": "otro"}, [], "admin")
        assert "DATABASE_URL debe apuntar a PostgreSQL" in error
    finally:
        await config.cerrar()


async def test_aplicar_cuando_gemini_cambia_prueba_el_modelo_principal_y_el_de_respaldo(config_panel):
    error = await config_panel.config.aplicar(
        {"gemini_model": "gemini-3.5-flash", "gemini_fallback_model": "gemini-3.6-flash"}, [], "admin")
    assert error is None
    assert [m for _, m, _ in config_panel.sonda.llamadas] == ["gemini-3.5-flash", "gemini-3.6-flash"]


async def test_aplicar_cuando_la_sonda_de_gemini_falla_rechaza_y_no_cambia_nada(config_panel):
    config_panel.sonda.falla = True
    error = await config_panel.config.aplicar({"gemini_model": "gemini-invalido"}, [], "admin")
    assert "Gemini no aceptó la configuración" in error and "RuntimeError" in error
    assert config_panel.config.efectivos.gemini_model == "gemini-3.5-flash-lite"
    assert "gemini_model" not in config_panel.config.ajustes


async def test_aplicar_cuando_no_hay_clave_de_gemini_no_prueba_nada(config_panel):
    assert await config_panel.config.aplicar({"gemini_api_key": ""}, [], "admin") is None
    assert await config_panel.config.aplicar({"gemini_model": "otro"}, [], "admin") is None
    assert config_panel.sonda.llamadas == []


async def test_aplicar_cuando_no_se_puede_construir_la_integracion_no_cambia_nada(config_panel):
    def no_arma(_):
        raise ValueError("Falta el token de Instagram.")

    config_panel.config._construir = no_arma
    error = await config_panel.config.aplicar({"rate_limit_max_messages": "20"}, [], "admin")
    assert error == "Falta el token de Instagram. No se cambió nada."
    assert config_panel.config.efectivos.rate_limit_max_messages == config_panel.config.base.rate_limit_max_messages


async def test_aplicar_cuando_todo_sale_bien_cierra_la_integracion_vieja_y_arranca_la_nueva(config_panel):
    viejo = config_panel.runtimes[-1]
    assert await config_panel.config.aplicar({"rate_limit_max_messages": "20"}, [], "admin") is None
    nuevo = config_panel.runtimes[-1]
    assert viejo.cerrado and nuevo.arrancado and nuevo is not viejo
    assert config_panel.config.efectivos.rate_limit_max_messages == 20


async def test_aplicar_cuando_la_nueva_integracion_no_arranca_vuelve_a_la_anterior(config_panel):
    config = config_panel.config
    original = config._construir
    llamadas = []

    def construir(settings):
        llamadas.append(settings)
        r = RuntimeFalso(falla_al_arrancar=len(llamadas) == 1)
        config_panel.runtimes.append(r)
        return r

    config._construir = construir
    error = await config.aplicar({"rate_limit_max_messages": "20"}, [], "admin")
    assert error == "No se pudo aplicar (RuntimeError). Se volvió a la configuración anterior."
    assert config.efectivos.rate_limit_max_messages == config.base.rate_limit_max_messages
    fallido, restaurado = config_panel.runtimes[-2], config_panel.runtimes[-1]
    assert fallido.cerrado and restaurado.arrancado and config._estado.runtime is restaurado
    config._construir = original


async def test_aplicar_cuando_tampoco_se_puede_restaurar_la_integracion_queda_detenida(config_panel):
    config = config_panel.config

    def construir(_):
        r = RuntimeFalso(falla_al_arrancar=True)
        config_panel.runtimes.append(r)
        return r

    config._construir = construir
    error = await config.aplicar({"rate_limit_max_messages": "20"}, [], "admin")
    assert "quedó detenida" in error and "Se volvió" not in error and config._estado.runtime is None
    assert all(r.cerrado for r in config_panel.runtimes[-2:])  # ni el fallido ni el de respaldo quedan abiertos


async def test_aplicar_cuando_no_hay_integracion_guarda_igual_el_cambio(panel):
    base = Settings(_env_file=None, database_url=panel.url)
    config = ConfiguracionViva(SimpleNamespace(), base, ConfiguracionStore(panel.url), construir=lambda s: None)
    await config.iniciar()
    try:
        assert await config.aplicar({"rate_limit_max_messages": "20"}, [], "admin") is None
        assert config.origen("rate_limit_max_messages") == "panel" and config._estado.runtime is None
    finally:
        await config.cerrar()


async def test_iniciar_cuando_la_configuracion_es_invalida_arranca_sin_integracion(panel):
    def construir(_):
        raise ValueError("Falta el token de Instagram para moderar.")

    estado = SimpleNamespace()
    config = ConfiguracionViva(estado, Settings(_env_file=None, database_url=panel.url),
                               ConfiguracionStore(panel.url), construir=construir)
    await config.iniciar()
    try:
        assert estado.runtime is None and estado.settings == config.base
    finally:
        await config.cerrar()


async def test_iniciar_cuando_no_se_puede_leer_la_base_usa_el_env(panel):
    class StoreRoto(ConfiguracionStore):
        async def leer(self):
            raise RuntimeError("base caída")

    estado = SimpleNamespace()
    config = ConfiguracionViva(estado, Settings(_env_file=None, database_url=panel.url), StoreRoto(panel.url),
                               construir=lambda s: RuntimeFalso())
    await config.iniciar()
    try:
        assert estado.settings == config.base and estado.runtime.arrancado
    finally:
        await config.cerrar()


# --- Zona de riesgo (validada en el backend) ---------------------------------------------------------


def test_zona_de_riesgo_cuando_se_declara_agrupa_las_cuatro_variables():
    assert set(RIESGO) == {"meta_send_enabled", "retention_purge_enabled", "retention_expiration_enabled",
                           "flacso_inquiries_token"}
    assert {EDITABLES[v].grupo for v in RIESGO} == {"Zona de riesgo"}


@pytest.mark.parametrize("variable,valor", [
    ("meta_send_enabled", "true"), ("retention_purge_enabled", "true"), ("retention_expiration_enabled", "true"),
    ("flacso_inquiries_token", "otro-token-de-consultas-de-32-caracteres"),
])
async def test_aplicar_cuando_cambia_una_opcion_de_riesgo_sin_confirmar_la_rechaza(config_panel, variable, valor):
    error = await config_panel.config.aplicar({variable: valor}, [], "admin")
    assert error == f"Para cambiar {variable} hay que escribir CONFIRMAR en la zona de riesgo."
    assert valor not in error and variable not in config_panel.config.ajustes


@pytest.mark.parametrize("escrito", ["confirmar", "SI", ""])
async def test_aplicar_cuando_la_confirmacion_no_es_la_palabra_exacta_la_rechaza(config_panel, escrito):
    error = await config_panel.config.aplicar({"meta_send_enabled": "true"}, [], "admin", escrito)
    assert "CONFIRMAR" in error and config_panel.config.efectivos.meta_send_enabled is False


async def test_aplicar_cuando_se_escribe_confirmar_aplica_el_cambio_de_riesgo(config_panel):
    assert await config_panel.config.aplicar({"meta_send_enabled": "true"}, [], "admin", " CONFIRMAR ") is None
    assert config_panel.config.efectivos.meta_send_enabled is True
    assert config_panel.config.origen("meta_send_enabled") == "panel"


async def test_aplicar_cuando_cambia_el_token_de_consultas_con_confirmar_queda_como_secreto(config_panel):
    nuevo = "otro-token-de-consultas-de-32-caracteres"
    assert await config_panel.config.aplicar({"flacso_inquiries_token": nuevo}, [], "admin", "CONFIRMAR") is None
    efectivo = config_panel.config.efectivos.flacso_inquiries_token
    assert isinstance(efectivo, SecretStr) and efectivo.get_secret_value() == nuevo and nuevo not in repr(config_panel.config.efectivos)


async def test_aplicar_cuando_se_restaura_una_opcion_de_riesgo_sin_confirmar_la_rechaza(config_panel):
    config = config_panel.config
    assert await config.aplicar({"meta_send_enabled": "true"}, [], "admin", "CONFIRMAR") is None
    assert "CONFIRMAR" in await config.aplicar({}, ["meta_send_enabled"], "admin")
    assert config.efectivos.meta_send_enabled is True
    assert await config.aplicar({}, ["meta_send_enabled"], "admin", "CONFIRMAR") is None
    assert config.efectivos.meta_send_enabled is False and config.origen("meta_send_enabled") == ".env"


async def test_aplicar_cuando_restaurar_no_cambia_el_valor_efectivo_no_pide_confirmar(config_panel):
    config = config_panel.config
    # Fijada en el panel con el mismo valor que el .env: volver al .env no cambia nada de verdad.
    assert await config.aplicar({"meta_send_enabled": "false"}, [], "admin") is None
    assert await config.aplicar({}, ["meta_send_enabled"], "admin") is None


async def test_aplicar_cuando_cambia_una_cuota_no_pide_confirmar_ni_deja_mensajes_en_revision(config_panel):
    assert await config_panel.config.aplicar({"rate_limit_max_messages": "20"}, [], "admin") is None
    assert config_panel.runtimes[-1].arrancado


# --- Rutas HTTP --------------------------------------------------------------------------------------


async def test_configuracion_cuando_el_admin_cambia_gemini_se_aplica_en_caliente(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http)
    r = await http.post("/admin/configuracion", data={
        "csrf": csrf, "v__gemini_model": "gemini-3.5-flash", "v__gemini_thinking_level": "low"})
    assert r.status_code == 303 and "aviso" in _query(r)
    assert config_panel.sonda.llamadas[-1][1:] == ("gemini-3.5-flash", "low")
    assert config_panel.config.efectivos.gemini_model == "gemini-3.5-flash"
    assert config_panel.config.origen("gemini_model") == "panel"


async def test_configuracion_cuando_se_activan_envios_sin_confirmar_se_rechaza(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http)
    sin = await http.post("/admin/configuracion", data={"csrf": csrf, "v__meta_send_enabled": "true"})
    assert "CONFIRMAR" in _query(sin)["error"][0] and config_panel.config.efectivos.meta_send_enabled is False
    con = await http.post("/admin/configuracion", data={
        "csrf": csrf, "v__meta_send_enabled": "true", "confirmacion": "CONFIRMAR"})
    assert "aviso" in _query(con) and config_panel.config.efectivos.meta_send_enabled is True
    assert "<strong>Respondiendo</strong> · envíos reales" in (await http.get("/admin/configuracion")).text


async def test_configuracion_cuando_se_restaura_una_opcion_de_riesgo_exige_confirmar(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http)
    await http.post("/admin/configuracion", data={"csrf": csrf, "v__retention_purge_enabled": "true", "confirmacion": "CONFIRMAR"})
    sin = await http.post("/admin/configuracion", data={"csrf": csrf, "restaurar__retention_purge_enabled": "si"})
    assert "CONFIRMAR" in _query(sin)["error"][0] and config_panel.config.efectivos.retention_purge_enabled is True
    con = await http.post("/admin/configuracion", data={
        "csrf": csrf, "restaurar__retention_purge_enabled": "si", "confirmacion": "CONFIRMAR"})
    assert "aviso" in _query(con) and config_panel.config.efectivos.retention_purge_enabled is False


async def test_configuracion_cuando_se_restaura_una_variable_vuelve_al_valor_del_env(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http)
    await http.post("/admin/configuracion", data={"csrf": csrf, "v__rate_limit_max_messages": "20"})
    assert config_panel.config.origen("rate_limit_max_messages") == "panel"
    r = await http.post("/admin/configuracion", data={"csrf": csrf, "restaurar__rate_limit_max_messages": "si"})
    assert r.status_code == 303 and config_panel.config.origen("rate_limit_max_messages") == ".env"


async def test_configuracion_cuando_se_borra_un_secreto_queda_vacio(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http)
    r = await http.post("/admin/configuracion", data={"csrf": csrf, "borrar__gemini_api_key": "si"})
    assert "aviso" in _query(r) and config_panel.config.efectivos.gemini_api_key.get_secret_value() == ""


async def test_configuracion_cuando_se_cambia_la_retencion_de_revision_se_guarda(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    assert 'name="v__meta_review_retention_days"' in pagina and 'name="v__meta_review_retention_enabled"' in pagina
    r = await http.post("/admin/configuracion", data={"csrf": csrf, "v__meta_review_retention_days": "14"})
    assert "aviso" in _query(r) and config_panel.config.efectivos.meta_review_retention_days == 14


async def test_configuracion_cuando_no_hay_configuracion_viva_el_post_da_404(panel):
    async with panel.http(panel.app(runtime=runtime_vacio())) as http:
        csrf = await entrar(http)
        r = await http.post("/admin/configuracion", data={"csrf": csrf, "v__gemini_model": "x"})
    assert r.status_code == 404


# --- Qué se ve y quién lo ve -------------------------------------------------------------------------


async def test_pagina_cuando_la_ve_el_admin_muestra_la_zona_de_riesgo_con_su_confirmacion(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    assert "<legend>Zona de riesgo</legend>" in pagina and 'name="confirmacion"' in pagina
    for variable in RIESGO:
        assert f'name="v__{variable}"' in pagina
    assert "confirmo_envios" not in pagina


async def test_pagina_cuando_la_ve_un_editor_no_muestra_la_zona_de_riesgo_y_su_post_se_rechaza(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http, "editora", CLAVE_EDITORA)
    pagina = (await http.get("/admin/configuracion")).text
    assert "Solo un usuario con rol admin puede cambiar la configuración" in pagina
    assert '<form method="post" action="/admin/configuracion">' not in pagina
    assert "Zona de riesgo" not in pagina
    for variable in RIESGO:
        assert f"<code>{variable}</code>" not in pagina
    assert "<code>gemini_model</code>" in pagina
    assert "Definido · valor oculto" in pagina and "Sin definir" in pagina
    assert "Configuración base" in pagina
    r = await http.post("/admin/configuracion", data={
        "csrf": csrf, "v__meta_send_enabled": "true", "confirmacion": "CONFIRMAR"})
    assert r.status_code == 403 and config_panel.config.efectivos.meta_send_enabled is False


async def test_pagina_cuando_hay_secretos_configurados_nunca_los_muestra(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    await http.post("/admin/configuracion", data={"csrf": csrf_de((await http.get("/admin/configuracion")).text),
                                                  "v__meta_verify_token": "verificador-secreto"})
    pagina = (await http.get("/admin/configuracion")).text
    for secreto in (TOKEN_CONSULTAS, CLAVE_GEMINI, TOKEN, "verificador-secreto"):
        assert secreto not in pagina
    assert 'id="estado-gemini_api_key">Configurado</span>' in pagina
    assert 'id="estado-meta_verify_token">Configurado</span>' in pagina
    # Solo lo guardado en el panel ofrece volver al valor base.
    assert 'name="restaurar__meta_verify_token"' in pagina and 'name="restaurar__gemini_api_key"' not in pagina


async def test_pagina_distingue_valores_vacios_de_opciones_desactivadas(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    assert 'id="estado-meta_messenger_access_token">Sin configurar</span>' in pagina
    assert re.search(r'<input id="cfg-gemini_fallback_model"[^>]* value=""', pagina)
    assert '<option value="false" selected>No</option>' in pagina


async def test_la_configuracion_se_edita_directo_salvo_los_secretos(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    for variable, e in EDITABLES.items():
        control = re.search(rf'<(?:input|select) id="cfg-{variable}"[^>]*>', pagina)
        assert control, variable
        secreto = e.tipo == "secreto"
        assert (" disabled" in control.group()) is secreto, variable
        assert (f'aria-controls="cfg-{variable}"' in pagina) is secreto, variable
    assert 'data-editar-config="Reemplazar" aria-controls="cfg-gemini_api_key"' in pagina
    assert 'data-editar-config="Cargar" aria-controls="cfg-meta_messenger_access_token"' in pagina
    assert 'name="borrar__gemini_api_key" value="si" disabled' in pagina
    assert "GEMINI_MODEL</span>" not in pagina and 'title="GEMINI_MODEL"' in pagina


async def test_pagina_cuando_se_arma_tiene_la_seccion_servidor_con_su_advertencia(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    assert "<legend>Servidor</legend>" in pagina
    servidor = pagina.split("<legend>Servidor</legend>")[1].split("</fieldset>")[0]
    assert 'name="v__public_base_url"' in servidor and 'name="v__meta_verify_token"' in servidor
    assert "tienen que coincidir con la app de Meta" in servidor
    assert 'name="v__public_base_url"' not in pagina.split("<legend>Telegram</legend>")[1].split("</fieldset>")[0]
    assert EDITABLES["public_base_url"].grupo == EDITABLES["meta_verify_token"].grupo == "Servidor"


async def test_pagina_cuando_la_ve_el_admin_avisa_antes_que_guardar_reinicia_la_recepcion(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    assert "Guardar reinicia la recepción de mensajes y comentarios" in pagina and "30 segundos" in pagina


async def test_pagina_cuando_se_arma_separa_los_canales_y_anuncia_whatsapp_sin_campos(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    for grupo in ("Meta: datos comunes", "Instagram", "Facebook (Messenger)", "WhatsApp"):
        assert f"<legend>{grupo}</legend>" in pagina
    assert pagina.index("<legend>Instagram</legend>") < pagina.index("<legend>Facebook (Messenger)</legend>") \
        < pagina.index("<legend>WhatsApp</legend>")
    assert "En proceso" in pagina and not any("whatsapp" in k for k in EDITABLES)
    assert EDITABLES["meta_instagram_enabled"].grupo == "Instagram"
    assert EDITABLES["meta_messenger_enabled"].grupo == "Facebook (Messenger)"


async def test_pagina_cuando_se_arma_organiza_las_secciones_en_paneles_desplegables(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    assert '<details class="config-desplegable"' in pagina and '<summary class="seccion-cabecera"' in pagina
    assert 'name="v__gemini_model"' in pagina and "data-barra-guardar" in pagina


async def test_pagina_cuando_hay_historial_lo_muestra_sin_valores(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http)
    await http.post("/admin/configuracion", data={"csrf": csrf, "v__rate_limit_max_messages": "20"})
    await http.post("/admin/configuracion", data={"csrf": csrf, "restaurar__rate_limit_max_messages": "si"})
    pagina = (await http.get("/admin/configuracion")).text
    assert "Últimos cambios" in pagina and "restauró el valor base" in pagina and "rate_limit_max_messages" in pagina


async def test_pagina_cuando_no_hay_configuracion_viva_es_solo_lectura_y_el_admin_ve_la_zona_de_riesgo(panel):
    async with panel.http(panel.app(runtime=runtime_vacio())) as http:
        await entrar(http)
        pagina = (await http.get("/admin/configuracion")).text
    assert "Cambiar la configuración requiere una base de datos persistente" in pagina
    assert "<code>flacso_inquiries_token</code>" in pagina


async def test_aplicar_mientras_drena_el_runtime_viejo_sigue_vigente_para_los_webhooks(config_panel):
    config, viejo = config_panel.config, config_panel.runtimes[0]
    vigente_al_drenar = []

    async def drenar():
        vigente_al_drenar.append(config._estado.runtime is viejo)

    viejo.detener_consumidores = drenar
    assert await config.aplicar({"rate_limit_max_messages": "21"}, [], "admin") is None
    assert vigente_al_drenar == [True] and viejo.cerrado and config._estado.runtime is config_panel.runtimes[-1]


async def test_aplicar_cuando_se_cancela_el_pedido_el_reemplazo_termina_igual(config_panel):
    import asyncio

    config, viejo = config_panel.config, config_panel.runtimes[0]
    liberar = asyncio.Event()

    async def drenar_lento():
        await liberar.wait()

    viejo.detener_consumidores = drenar_lento
    pedido = asyncio.create_task(config.aplicar({"rate_limit_max_messages": "22"}, [], "admin"))
    await asyncio.sleep(0.05)
    pedido.cancel()
    liberar.set()
    for _ in range(50):
        if config._estado.runtime is config_panel.runtimes[-1] and config_panel.runtimes[-1].arrancado:
            break
        await asyncio.sleep(0.02)
    assert viejo.cerrado and config_panel.runtimes[-1].arrancado
    assert config._estado.runtime is config_panel.runtimes[-1]


async def test_configuracion_cuando_un_secreto_llega_solo_con_espacios_no_lo_borra(config_panel):
    http = config_panel.http
    csrf = await _csrf_config(http)
    antes = config_panel.config.efectivos.gemini_api_key.get_secret_value()
    assert antes
    await http.post("/admin/configuracion", data={"csrf": csrf, "v__gemini_api_key": "   "})
    assert config_panel.config.efectivos.gemini_api_key.get_secret_value() == antes


async def test_pagina_cuando_se_arma_rotula_la_vinculacion_de_publicaciones(config_panel):
    http = config_panel.http
    await _csrf_config(http)
    pagina = (await http.get("/admin/configuracion")).text
    assert "Vincular publicaciones de Instagram" in pagina
