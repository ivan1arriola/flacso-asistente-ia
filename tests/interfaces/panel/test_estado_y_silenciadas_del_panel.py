"""Aviso de estado, pausa desde el panel, pantalla de silenciadas y ajustes con unidades de presentación."""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from asistente.config import EDITABLES, GRUPOS, _num, a_guardable, a_pantalla
from asistente.infrastructure.meta.silenciadas import SilenciadasStore
from asistente.interfaces import admin_vistas
from dobles_panel import CLAVE_EDITORA, csrf_de, entrar, fallos_limpios, panel  # noqa: F401
from test_configuracion_del_panel import config_panel  # noqa: F401


def _query(r) -> dict:
    return parse_qs(urlparse(r.headers["location"]).query)


def _envios(config_panel, valor: bool) -> None:
    ajustes = config_panel.config.efectivos.model_copy(update={"meta_send_enabled": valor})
    config_panel.config._estado.settings = ajustes


async def _admin(config_panel):
    await entrar(config_panel.http)
    return csrf_de((await config_panel.http.get("/admin/configuracion")).text)


# --- Aviso de estado ---------------------------------------------------------------------------------


async def test_estado_cuando_responde_con_envios_reales_dice_respondiendo_y_ofrece_pausar(config_panel):
    _envios(config_panel, True)
    await _admin(config_panel)
    pagina = (await config_panel.http.get("/admin/chat")).text
    assert "<strong>Respondiendo</strong>" in pagina and "Pausar respuestas" in pagina
    assert "Modo prueba" not in pagina and "Reanudar respuestas" not in pagina
    assert 'role="status" aria-live="polite"' in pagina


async def test_estado_cuando_los_envios_estan_apagados_avisa_modo_prueba_con_enlace_al_ajuste(config_panel):
    await _admin(config_panel)
    pagina = (await config_panel.http.get("/admin/usuarios")).text
    assert "Modo prueba:</strong> no se envía nada" in pagina and 'href="/admin/configuracion">Ver «Envíos reales»' in pagina
    assert "Respondiendo" not in pagina


async def test_pausa_cuando_el_admin_pausa_y_reanuda_queda_en_el_historial_y_cambia_el_aviso(config_panel):
    _envios(config_panel, True)
    http = config_panel.http
    csrf = await _admin(config_panel)
    r = await http.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar", "volver": "/admin/usuarios"})
    assert r.status_code == 303 and r.headers["location"] == "/admin/usuarios"
    assert config_panel.config.efectivos.respuestas_pausadas is True
    pagina = (await http.get("/admin/usuarios")).text
    assert re.search(r"En pausa desde las \d\d:\d\d\.</strong> No se contesta ningún mensaje\.", pagina)
    assert "Reanudar respuestas" in pagina and "Pausar respuestas" not in pagina and "Respondiendo" not in pagina
    historial = await config_panel.config.store.historial()
    assert historial[0]["variable"] == "respuestas_pausadas" and historial[0]["usuario"] == "admin"

    sin = await http.post("/admin/pausa", data={"csrf": csrf, "accion": "reanudar"})
    assert "confirmar" in _query(sin)["error"][0] and config_panel.config.efectivos.respuestas_pausadas is True
    con = await http.post("/admin/pausa", data={"csrf": csrf, "accion": "reanudar", "confirmar": "si", "volver": "//otro.sitio"})
    assert con.headers["location"] == "/admin/chat" and config_panel.config.efectivos.respuestas_pausadas is False
    assert len(await config_panel.config.store.historial()) == 2
    assert "En pausa" not in (await http.get("/admin/chat")).text


async def test_pausa_cuando_la_accion_es_invalida_o_no_hay_configuracion_responde_con_error(config_panel, panel):
    http = config_panel.http
    csrf = await _admin(config_panel)
    r = await http.post("/admin/pausa", data={"csrf": csrf, "accion": "borrar"})
    assert _query(r)["error"] == ["Acción inválida."]
    app = panel.app()
    app.state.config = None
    async with panel.http(app) as sin_config:
        csrf = await entrar(sin_config)
        r = await sin_config.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar"})
    assert "no está disponible" in _query(r)["error"][0]


async def test_pausa_cuando_falla_el_guardado_muestra_el_motivo(config_panel):
    csrf = await _admin(config_panel)

    async def falla(pausada, usuario):
        return "No se pudo guardar el cambio."

    config_panel.config.fijar_pausa = falla
    r = await config_panel.http.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar"})
    assert _query(r)["error"] == ["No se pudo guardar el cambio."]


async def test_pausa_cuando_es_editor_o_falta_el_csrf_no_puede_pausar_ni_ve_botones(config_panel):
    http = config_panel.http
    csrf = await _admin(config_panel)
    sin_csrf = await http.post("/admin/pausa", data={"accion": "pausar"})
    assert sin_csrf.status_code == 403 and config_panel.config.efectivos.respuestas_pausadas is False
    await http.post("/admin/salir", data={"csrf": csrf})
    csrf_editora = await entrar(http, "editora", CLAVE_EDITORA)
    assert (await http.post("/admin/pausa", data={"csrf": csrf_editora, "accion": "pausar"})).status_code == 403
    assert config_panel.config.efectivos.respuestas_pausadas is False
    pagina = (await http.get("/admin/chat")).text
    assert "Modo prueba" in pagina and "Pausar respuestas" not in pagina and 'action="/admin/pausa"' not in pagina


async def test_estado_cuando_hay_silenciadas_las_cuenta_en_el_aviso_y_en_el_menu(config_panel):
    await _admin(config_panel)
    almacen = SilenciadasStore(config_panel.panel.url)
    ahora = datetime.now(UTC)
    await almacen.silenciar("c1", "instagram", "a", "rafaga", {}, ahora, ahora)
    pagina = (await config_panel.http.get("/admin/chat")).text
    assert "1 conversación silenciada</strong>" in pagina and "Silenciadas (1)" in pagina
    await almacen.silenciar("c2", "messenger", "a", "bot", {}, ahora, ahora)
    assert "2 conversaciones silenciadas</strong>" in (await config_panel.http.get("/admin/chat")).text
    await almacen.close()


async def test_estado_cuando_no_se_pueden_contar_las_silenciadas_la_pantalla_igual_carga(config_panel, monkeypatch):
    await _admin(config_panel)

    async def roto(self):
        raise RuntimeError("sin base")

    monkeypatch.setattr(SilenciadasStore, "contar", roto)
    r = await config_panel.http.get("/admin/chat")
    assert r.status_code == 200 and "Silenciadas" in r.text and "Silenciadas (" not in r.text
    assert "conversaciones silenciadas" not in r.text and "conversación silenciada" not in r.text


# --- Pantalla de silenciadas -------------------------------------------------------------------------


@pytest.fixture
async def almacen(config_panel):
    almacen = SilenciadasStore(config_panel.panel.url)
    yield almacen
    await almacen.close()


async def _sembrar(almacen):
    ahora = datetime.now(UTC)
    rafaga = await almacen.silenciar("conv-secreta-1", "instagram", "a", "rafaga",
                                     {"senales": [], "mensajes": 18, "minutos": 3}, ahora, ahora)
    bot = await almacen.silenciar("conv-secreta-2", "messenger", "a", "bot",
                                  {"senales": ["eco", "menu"]}, ahora + timedelta(seconds=1), ahora)
    manual = await almacen.silenciar("conv-secreta-3", "instagram", "a", "manual", {}, ahora + timedelta(seconds=2), ahora,
                                     permanente=True)
    return rafaga, bot, manual


async def test_silenciadas_cuando_no_hay_ninguna_lo_dice(config_panel):
    await _admin(config_panel)
    r = await config_panel.http.get("/admin/silenciadas")
    assert r.status_code == 200 and "<h1>Conversaciones silenciadas</h1>" in r.text
    assert "No hay conversaciones silenciadas. El bot contesta a todos." in r.text
    assert "Vuelven solas tras 60 min sin mensajes, salvo las silenciadas siempre." in r.text
    assert "Silenciadas (0)" in r.text


async def test_silenciadas_cuando_hay_las_muestra_en_palabras_sin_ids_ni_textos(config_panel, almacen):
    await _sembrar(almacen)
    await _admin(config_panel)
    pagina = (await config_panel.http.get("/admin/silenciadas")).text
    assert "18 mensajes en 3 minutos" in pagina and "devuelve nuestro propio texto, usa un menú de bot" in pagina
    assert "Ráfaga" in pagina and "Parece un bot" in pagina and "A mano" in pagina
    assert "Facebook" in pagina and "Vuelve sola" in pagina and "Siempre" in pagina
    assert "conv-secreta" not in pagina
    assert pagina.count("Silenciar siempre<") == 2 and pagina.count("Reanudar<") == 3
    assert 'name="motivo"' in pagina and '<label for="filtro-motivo">Motivo</label>' in pagina


async def test_silenciadas_cuando_se_filtra_por_motivo_muestra_solo_ese(config_panel, almacen):
    await _sembrar(almacen)
    await _admin(config_panel)
    pagina = (await config_panel.http.get("/admin/silenciadas?motivo=bot")).text
    assert "Parece un bot</td>" in pagina and "Ráfaga</td>" not in pagina and "A mano</td>" not in pagina
    assert '<option value="bot" selected>' in pagina
    vacia = (await config_panel.http.get("/admin/silenciadas?motivo=manual&x=1")).text
    assert "A mano</td>" in vacia
    ninguna = (await config_panel.http.get("/admin/silenciadas?motivo=inventado")).text
    assert "Ráfaga</td>" in ninguna  # un motivo desconocido equivale a «Todos»


async def test_silenciadas_cuando_el_filtro_no_encuentra_nada_lo_dice(config_panel, almacen):
    ahora = datetime.now(UTC)
    await almacen.silenciar("c", "instagram", "a", "rafaga", {}, ahora, ahora)
    await _admin(config_panel)
    assert "No hay conversaciones silenciadas por este motivo." in (
        await config_panel.http.get("/admin/silenciadas?motivo=bot")).text


async def test_silenciadas_cuando_el_admin_reanuda_la_conversacion_sale_de_la_lista_y_el_doble_envio_no_repite(config_panel, almacen):
    rafaga, _, _ = await _sembrar(almacen)
    csrf = await _admin(config_panel)
    datos = {"csrf": csrf, "accion": "r", "id": rafaga["id"], "episodio": rafaga["episodio"], "motivo": "rafaga"}
    r = await config_panel.http.post("/admin/silenciadas/accion", data=datos)
    assert r.status_code == 303 and r.headers["location"].startswith("/admin/silenciadas?motivo=rafaga&")
    assert _query(r)["aviso"] == ["Reanudada."]
    assert await almacen.silenciada("conv-secreta-1") is None
    assert (await almacen.obtener(rafaga["id"]))["reanudada_por"] == "panel:admin"
    segundo = await config_panel.http.post("/admin/silenciadas/accion", data=datos)
    assert _query(segundo)["error"] == ["Ya estaba reanudada."]


async def test_silenciadas_cuando_el_episodio_es_viejo_no_toca_el_silencio_nuevo(config_panel, almacen):
    rafaga, _, _ = await _sembrar(almacen)
    ahora = datetime.now(UTC)
    nuevo = await almacen.silenciar("conv-secreta-1", "instagram", "a", "rafaga", {}, ahora, ahora)
    assert nuevo["episodio"] == rafaga["episodio"] + 1
    csrf = await _admin(config_panel)
    for accion in ("r", "p"):
        r = await config_panel.http.post("/admin/silenciadas/accion", data={
            "csrf": csrf, "accion": accion, "id": rafaga["id"], "episodio": rafaga["episodio"]})
        assert _query(r)["error"] == ["Esa conversación ya cambió: actualizá la lista."]
    fila = await almacen.silenciada("conv-secreta-1")
    assert fila is not None and fila["permanente"] is False


async def test_silenciadas_cuando_se_silencia_siempre_deja_de_ofrecerse_y_el_doble_envio_avisa(config_panel, almacen):
    rafaga, _, _ = await _sembrar(almacen)
    csrf = await _admin(config_panel)
    datos = {"csrf": csrf, "accion": "p", "id": rafaga["id"], "episodio": rafaga["episodio"]}
    r = await config_panel.http.post("/admin/silenciadas/accion", data=datos)
    assert _query(r)["aviso"] == ["Silenciada siempre."]
    assert (await almacen.silenciada("conv-secreta-1"))["permanente"] is True
    assert _query(await config_panel.http.post("/admin/silenciadas/accion", data=datos))["error"] == ["Ya estaba silenciada siempre."]
    assert (await config_panel.http.get("/admin/silenciadas")).text.count("Silenciar siempre<") == 1


async def test_silenciadas_cuando_los_datos_son_invalidos_responde_con_error(config_panel):
    csrf = await _admin(config_panel)
    for datos in ({"accion": "x", "id": "1", "episodio": "1"}, {"accion": "r", "id": "a", "episodio": "1"},
                  {"accion": "r", "id": "1"}):
        r = await config_panel.http.post("/admin/silenciadas/accion", data={"csrf": csrf, **datos})
        assert _query(r)["error"] == ["Acción inválida."]


async def test_silenciadas_cuando_es_editor_ve_la_lista_sin_botones_y_no_puede_decidir(config_panel, almacen):
    rafaga, _, _ = await _sembrar(almacen)
    http = config_panel.http
    csrf = await _admin(config_panel)
    await http.post("/admin/salir", data={"csrf": csrf})
    csrf = await entrar(http, "editora", CLAVE_EDITORA)
    pagina = (await http.get("/admin/silenciadas")).text
    assert "Ráfaga" in pagina and "Reanudar<" not in pagina and "Silenciar siempre<" not in pagina and "<th>Acciones" not in pagina
    r = await http.post("/admin/silenciadas/accion", data={
        "csrf": csrf, "accion": "r", "id": rafaga["id"], "episodio": rafaga["episodio"]})
    assert r.status_code == 403 and await almacen.silenciada("conv-secreta-1") is not None
    sin_csrf = await http.post("/admin/silenciadas/accion", data={"accion": "r", "id": "1", "episodio": "1"})
    assert sin_csrf.status_code == 403


async def test_silenciadas_cuando_hay_integracion_reanudar_olvida_las_senales_del_detector(config_panel, almacen):
    from asistente.interfaces.meta.silenciadas import Silenciadas

    rafaga, _, _ = await _sembrar(almacen)
    servicio = Silenciadas(almacen)
    olvidadas = []
    servicio.detector.olvidar = olvidadas.append
    config_panel.runtimes[0].silenciadas = servicio
    csrf = await _admin(config_panel)
    await config_panel.http.post("/admin/silenciadas/accion", data={
        "csrf": csrf, "accion": "r", "id": rafaga["id"], "episodio": rafaga["episodio"]})
    assert olvidadas == ["conv-secreta-1"]


async def test_silenciadas_cuando_el_almacen_lista_ordena_lo_mas_reciente_primero_y_excluye_reanudadas(almacen):
    rafaga, bot, _ = await _sembrar(almacen)
    await almacen.reanudar(bot["id"], bot["episodio"], "x", datetime.now(UTC))
    assert [f["conversation_id"] for f in await almacen.listar()] == ["conv-secreta-3", "conv-secreta-1"]
    assert [f["motivo"] for f in await almacen.listar("rafaga")] == ["rafaga"]


# --- Configuración reordenada ------------------------------------------------------------------------


def test_editables_cuando_se_revisan_todo_campo_tiene_grupo_etiqueta_y_ayuda():
    for variable, e in EDITABLES.items():
        assert e.grupo in GRUPOS, variable
        assert variable in admin_vistas._ETIQUETAS_CONFIG and variable in admin_vistas._AYUDA_CONFIG, variable
    assert set(admin_vistas._ETIQUETAS_CONFIG) == set(EDITABLES) == set(admin_vistas._AYUDA_CONFIG)
    assert all(g in admin_vistas._SUBTITULOS_CONFIG for g in GRUPOS)
    assert all("—" not in t for t in (*admin_vistas._AYUDA_CONFIG.values(), *admin_vistas._ETIQUETAS_CONFIG.values()))


async def test_configuracion_cuando_se_arma_ordena_los_grupos_y_explica_cada_ajuste(config_panel):
    await _admin(config_panel)
    pagina = (await config_panel.http.get("/admin/configuracion")).text
    orden = ["Respuestas automáticas", "Instagram", "Facebook (Messenger)", "Telegram", "Gemini", "Retención de datos",
             "Avanzado", "Zona de riesgo"]
    posiciones = [pagina.index(f"<legend>{g}</legend>") for g in orden]
    assert posiciones == sorted(posiciones)
    assert pagina.index("<legend>Zona de riesgo</legend>") < pagina.index("Solo por SSH</h2>")
    assert '<details class="config-desplegable" open>' in pagina and pagina.count(" open>") == 1
    assert "Si una conversación manda más de 15 mensajes en 3 minutos, el bot deja de contestarle y te avisa por Telegram." in pagina
    assert "Cada persona puede mandar hasta 8 mensajes por 1 minuto." in pagina
    assert "Por defecto: 1 minuto." in pagina and "Por defecto: 144 horas." in pagina and "Por defecto: Sí." in pagina and "Por defecto: 180 días." in pagina
    assert "Envíos reales (si está apagado, modo prueba: no se envía nada)" in pagina
    zona = pagina.split("<legend>Zona de riesgo</legend>")[1].split("</fieldset>")[0]
    assert 'name="v__meta_send_enabled"' in zona and 'name="confirmacion"' in zona
    avanzado = pagina.split("<legend>Avanzado</legend>")[1].split("</fieldset>")[0]
    assert "Sesión sin actividad</label>" in avanzado and 'name="v__session_idle_ttl_seconds" value="180"' in avanzado
    assert re.search(r'name="v__session_idle_ttl_seconds"[^>]*><span class="campo-unidad">días</span>', avanzado)
    assert 'aria-describedby="ayuda-freno_mensajes"' in pagina
    for variable in EDITABLES:
        assert f'name="v__{variable}"' in pagina


async def test_configuracion_cuando_la_ve_un_editor_muestra_los_tiempos_con_su_unidad(config_panel):
    http = config_panel.http
    csrf = await _admin(config_panel)
    await http.post("/admin/salir", data={"csrf": csrf})
    await entrar(http, "editora", CLAVE_EDITORA)
    pagina = (await http.get("/admin/configuracion")).text
    assert re.search(r"rate_limit_window_seconds</code></td><td[^>]*><strong>1</strong> minuto</td>", pagina)
    assert re.search(r"session_idle_ttl_seconds</code></td><td[^>]*><strong>180</strong> días</td>", pagina)


def test_conversion_cuando_se_va_y_vuelve_de_segundos_no_pierde_nada():
    assert a_pantalla("rate_limit_window_seconds", "60.0") == "1" and a_pantalla("session_idle_ttl_seconds", "15552000") == "180"
    assert a_pantalla("session_options_ttl_seconds", "90") == "1.5" and a_guardable("session_options_ttl_seconds", "1,5") == "90"
    assert a_guardable("session_idle_ttl_seconds", "180") == "15552000"
    assert a_pantalla("gemini_model", "x") == "x" and a_guardable("freno_minutos", "3") == "3"
    assert a_guardable("rate_limit_window_seconds", "mucho") == "mucho" and a_pantalla("rate_limit_window_seconds", "n/a") == "n/a"


async def test_configuracion_cuando_se_manda_lo_mismo_en_otra_unidad_no_genera_cambios_falsos(config_panel):
    http = config_panel.http
    csrf = await _admin(config_panel)
    r = await http.post("/admin/configuracion", data={
        "csrf": csrf, "v__rate_limit_window_seconds": "1", "v__session_idle_ttl_seconds": "180.0",
        "v__meta_processing_timeout_seconds": "3", "v__session_options_ttl_seconds": "60"})
    assert _query(r)["error"] == ["No hay cambios para aplicar."]
    assert await config_panel.config.store.historial() == [] and config_panel.config.ajustes == {}


async def test_configuracion_cuando_se_cambia_un_tiempo_se_guarda_en_segundos(config_panel):
    http = config_panel.http
    csrf = await _admin(config_panel)
    r = await http.post("/admin/configuracion", data={
        "csrf": csrf, "v__rate_limit_window_seconds": "2", "v__session_idle_ttl_seconds": "90",
        "v__session_options_ttl_seconds": "0,5"})
    assert "aviso" in _query(r)
    efectivos = config_panel.config.efectivos
    assert efectivos.rate_limit_window_seconds == 120 and efectivos.session_idle_ttl_seconds == 7776000
    assert efectivos.session_options_ttl_seconds == 30
    assert set(config_panel.config.ajustes) == {"rate_limit_window_seconds", "session_idle_ttl_seconds", "session_options_ttl_seconds"}
    pagina = (await http.get("/admin/configuracion")).text
    assert 'name="v__rate_limit_window_seconds" value="2"' in pagina and 'name="v__session_idle_ttl_seconds" value="90"' in pagina


async def test_configuracion_cuando_el_tiempo_no_es_un_numero_lo_rechaza_nombrando_la_variable(config_panel):
    csrf = await _admin(config_panel)
    r = await config_panel.http.post("/admin/configuracion", data={"csrf": csrf, "v__rate_limit_window_seconds": "mucho"})
    assert _query(r)["error"] == ["Valor inválido en: rate_limit_window_seconds."]


# --- Revisión: pausa y confirmaciones ----------------------------------------------------------------


async def test_estado_cuando_el_historial_falla_con_la_pausa_activa_las_pantallas_cargan(config_panel):
    csrf = await _admin(config_panel)
    await config_panel.http.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar"})

    async def roto(limite=20):
        raise RuntimeError("sin historial")

    config_panel.config.store.historial = roto
    pagina = (await config_panel.http.get("/admin/chat")).text
    assert "<strong>En pausa.</strong> No se contesta ningún mensaje." in pagina


async def test_estado_cuando_la_pausa_es_de_otro_dia_muestra_la_fecha(config_panel):
    csrf = await _admin(config_panel)
    await config_panel.http.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar"})

    async def vieja(limite=20):
        return [{"variable": "respuestas_pausadas", "fecha": datetime(2020, 3, 5, 15, 30, tzinfo=UTC)}]

    config_panel.config.store.historial = vieja
    pagina = (await config_panel.http.get("/admin/chat")).text
    assert re.search(r"En pausa desde el 05/03 a las \d\d:\d\d\.", pagina)


async def test_pausa_cuando_ya_esta_en_ese_estado_no_vuelve_a_guardar_y_los_errores_vuelven_a_su_pantalla(config_panel):
    http = config_panel.http
    csrf = await _admin(config_panel)
    await http.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar"})
    await http.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar"})
    assert len(await config_panel.config.store.historial()) == 1
    await http.post("/admin/pausa", data={"csrf": csrf, "accion": "reanudar", "confirmar": "si"})
    r = await http.post("/admin/pausa", data={"csrf": csrf, "accion": "reanudar", "confirmar": "si"})
    assert r.status_code == 303 and len(await config_panel.config.store.historial()) == 2
    r = await http.post("/admin/pausa", data={"csrf": csrf, "accion": "reanudar", "volver": "/admin/silenciadas"})
    assert r.headers["location"].startswith("/admin/silenciadas?error=")
    r = await http.post("/admin/pausa", data={"csrf": csrf, "accion": "reanudar", "volver": "/admin/chat"})
    assert r.headers["location"].startswith("/admin/configuracion?error=")


async def test_configuracion_cuando_se_reanuda_desde_el_ajuste_pide_la_misma_confirmacion(config_panel):
    http = config_panel.http
    csrf = await _admin(config_panel)
    await http.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar"})
    sin = await http.post("/admin/configuracion", data={"csrf": csrf, "v__respuestas_pausadas": "false"})
    assert "Confirmo que se vuelve a contestar" in _query(sin)["error"][0]
    assert config_panel.config.efectivos.respuestas_pausadas is True
    restaurar = await http.post("/admin/configuracion", data={"csrf": csrf, "restaurar__respuestas_pausadas": "si"})
    assert "error" in _query(restaurar) and config_panel.config.efectivos.respuestas_pausadas is True
    con = await http.post("/admin/configuracion", data={"csrf": csrf, "v__respuestas_pausadas": "false", "confirmar": "si"})
    assert "aviso" in _query(con) and config_panel.config.efectivos.respuestas_pausadas is False
    await http.post("/admin/pausa", data={"csrf": csrf, "accion": "pausar"})
    con = await http.post("/admin/configuracion", data={
        "csrf": csrf, "v__respuestas_pausadas": "false", "confirmacion": "CONFIRMAR"})
    assert "aviso" in _query(con) and config_panel.config.efectivos.respuestas_pausadas is False
    # Pausar nunca pide confirmación.
    r = await http.post("/admin/configuracion", data={"csrf": csrf, "v__respuestas_pausadas": "true"})
    assert "aviso" in _query(r) and config_panel.config.efectivos.respuestas_pausadas is True
    assert 'name="confirmar" value="si"> Confirmo que se vuelve a contestar' in (await http.get("/admin/configuracion")).text


def test_numeros_cuando_son_raros_se_formatean_sin_notacion_cientifica_ni_perdida():
    assert a_guardable("session_idle_ttl_seconds", "14.00001") == "1209600.864"
    assert a_pantalla("session_idle_ttl_seconds", "1209600.864") == "14"
    assert _num(1e6) == "1000000" and _num(2.5) == "2.5" and _num(0.0004) == "0"
    assert a_guardable("meta_max_pending_events", "1e6") == "1000000"
    for malo in ("nan", "inf", "-Infinity", "+inf"):
        assert a_guardable("rate_limit_window_seconds", malo) == ""
    with pytest.raises(ValueError):
        _num(float("nan"))
    assert a_pantalla("rate_limit_window_seconds", "nan") == "nan"


async def test_configuracion_cuando_se_escribe_nan_o_inf_lo_rechaza(config_panel):
    csrf = await _admin(config_panel)
    for malo in ("nan", "inf"):
        r = await config_panel.http.post("/admin/configuracion", data={"csrf": csrf, "v__rate_limit_window_seconds": malo})
        assert "Valor inválido en: rate_limit_window_seconds" in _query(r)["error"][0]
    assert config_panel.config.efectivos.rate_limit_window_seconds == 60


async def test_configuracion_cuando_hay_un_solo_mensaje_o_dia_usa_el_singular(config_panel):
    csrf = await _admin(config_panel)
    await config_panel.http.post("/admin/configuracion", data={
        "csrf": csrf, "v__freno_mensajes": "1", "v__rate_limit_max_messages": "1", "v__session_retention_days": "1"})
    pagina = (await config_panel.http.get("/admin/configuracion")).text
    assert "más de 1 mensaje en 3 minutos" in pagina and "hasta 1 mensaje por 1 minuto" in pagina
    assert "por más de 1 día." in pagina and "1 días" not in pagina and "1 mensajes" not in pagina
    assert "Solo rige con «Expiración de sesiones» encendida" in pagina
    assert "Atender comentarios (Instagram y Facebook)" in pagina
