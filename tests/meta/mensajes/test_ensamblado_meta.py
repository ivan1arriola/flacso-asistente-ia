"""`meta_container`: validación de cuentas, armado del runtime y su ciclo de vida. SQLite temporal, sin red."""

import pytest

from asistente.config import Settings
from asistente.meta_container import MetaRuntime, build_meta_runtime, cuentas_configuradas

TOKEN_PRUEBA = "t" * 40


def _ajustes(tmp_path=None, **extra) -> Settings:
    base = dict(
        _env_file=None, gemini_api_key="ficticia", flacso_inquiries_token=TOKEN_PRUEBA,
        meta_graph_api_version="v26.0", meta_verify_token="verify-ficticio",
        meta_messenger_enabled=True, meta_messenger_page_id="123", meta_messenger_app_secret="secreto",
    )
    if tmp_path is not None:
        base["database_url"] = f"sqlite+aiosqlite:///{tmp_path / 'meta.db'}"
    return Settings(**{**base, **extra})


def _instagram(**extra) -> dict:
    return dict(
        meta_instagram_enabled=True, meta_instagram_account_id="456",
        meta_instagram_access_token="tok-ig", meta_instagram_app_secret="secreto-ig", **extra,
    )


# --- cuentas_configuradas ----------------------------------------------------------------------


def test_cuentas_sin_canales_habilitados_es_vacio():
    assert cuentas_configuradas(Settings(_env_file=None)) == {}


def test_cuentas_con_ambos_canales_arma_una_por_canal():
    cuentas = cuentas_configuradas(_ajustes(**_instagram()))
    assert set(cuentas) == {"messenger", "instagram"}
    assert cuentas["instagram"].account_id == "456" and cuentas["messenger"].api_version == "v26.0"


@pytest.mark.parametrize(
    ("cambio", "mensaje"),
    [
        ({"meta_graph_api_version": "26"}, "META_GRAPH_API_VERSION"),
        ({"meta_messenger_page_id": "abc"}, "ID de cuenta de messenger"),
        ({"meta_messenger_app_secret": ""}, "secretos de verificación de messenger"),
        ({"meta_verify_token": ""}, "secretos de verificación de messenger"),
        ({"meta_send_enabled": True}, "token de acceso de messenger"),
    ],
)
def test_cuentas_con_configuracion_incompleta_lanza_error(cambio, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        cuentas_configuradas(_ajustes(**cambio))


# --- build_meta_runtime: rechazos --------------------------------------------------------------


def test_runtime_en_produccion_con_problemas_lanza_error(tmp_path):
    with pytest.raises(ValueError, match="no apta para producción"):
        build_meta_runtime(_ajustes(tmp_path, entorno="produccion"))


def test_runtime_con_moderacion_sin_requisitos_lanza_error(tmp_path):
    with pytest.raises(ValueError, match="Para moderar"):
        build_meta_runtime(_ajustes(tmp_path, meta_moderacion_enabled=True))


def test_runtime_con_publicaciones_sin_requisitos_lanza_error(tmp_path):
    with pytest.raises(ValueError, match="vincular publicaciones"):
        build_meta_runtime(_ajustes(tmp_path, meta_publicaciones_enabled=True))


def test_runtime_sin_cuentas_devuelve_none():
    assert build_meta_runtime(Settings(_env_file=None)) is None


@pytest.mark.parametrize("url", ["", "sqlite+aiosqlite:///:memory:"])
def test_runtime_sin_base_persistente_lanza_error(url):
    with pytest.raises(ValueError, match="DATABASE_URL persistente"):
        build_meta_runtime(_ajustes(database_url=url))


def test_runtime_sin_clave_de_gemini_lanza_error(tmp_path, monkeypatch):
    ajustes = _ajustes(tmp_path)
    monkeypatch.setattr(type(ajustes.gemini_api_key), "__bool__", lambda self: False, raising=False)
    with pytest.raises(ValueError, match="proveedor del asistente"):
        build_meta_runtime(ajustes)


# --- build_meta_runtime: armado ----------------------------------------------------------------


async def test_runtime_minimo_solo_tiene_mensajes_directos(tmp_path):
    runtime = build_meta_runtime(_ajustes(tmp_path, meta_review_retention_enabled=True))
    try:
        assert isinstance(runtime, MetaRuntime)
        assert runtime.comentarios is None and runtime.publicaciones is None and runtime.despachador is None
        assert runtime.recursos_extra == () and runtime.webhook_telegram == ""
    finally:
        await runtime.close()


async def test_runtime_completo_arma_comentarios_moderacion_publicaciones_y_telegram(tmp_path):
    runtime = build_meta_runtime(_ajustes(
        tmp_path, **_instagram(
            meta_comentarios_enabled=True, meta_moderacion_enabled=True, meta_publicaciones_enabled=True,
        ),
        telegram_bot_token="123:abc", telegram_chat_id="-100", telegram_usuarios_autorizados="1, 2",
        public_base_url="https://asistente.example.org/", moderacion_palabras_extra="a, b",
        moderacion_palabras_permitidas="c",
    ))
    try:
        assert runtime.consumidor_comentarios is not None and runtime.decisiones is not None
        assert runtime.publicaciones is not None and runtime.avisos_moderacion is not None
        assert runtime.webhook_telegram == "https://asistente.example.org/telegram/webhook"
        assert runtime.despachador is not None
        assert runtime.aplicacion.salud.avisar is not None  # con Telegram, la salud de la IA avisa
        assert runtime.consumidor.vigia.avisar is not None  # y también los rechazos de Meta
        if runtime.consumidor_comentarios is not None:
            assert runtime.consumidor_comentarios.vigia is runtime.consumidor.vigia
    finally:
        await runtime.close()


async def test_runtime_con_moderacion_y_clave_de_gemini_conecta_la_moderacion_al_consumidor(tmp_path):
    runtime = build_meta_runtime(_ajustes(
        tmp_path, **_instagram(meta_comentarios_enabled=True, meta_moderacion_enabled=True),
        telegram_bot_token="123:abc", telegram_chat_id="-100", public_base_url="https://x.org",
        gemini_api_key="ficticia",
    ))
    try:
        assert runtime.avisos_moderacion is not None
        assert runtime.consumidor_comentarios.moderacion is not None
    finally:
        await runtime.close()


async def test_runtime_con_comentarios_sin_moderacion_ni_publicaciones_no_tiene_telegram(tmp_path):
    runtime = build_meta_runtime(_ajustes(tmp_path, **_instagram(meta_comentarios_enabled=True)))
    try:
        assert runtime.consumidor_comentarios is not None
        assert runtime.avisos_moderacion is None and runtime.despachador is None
    finally:
        await runtime.close()


async def test_aviso_de_salud_cuando_telegram_no_envia_lo_registra_en_el_log(tmp_path, monkeypatch, caplog):
    runtime = build_meta_runtime(_ajustes(tmp_path, telegram_bot_token="123:abc", telegram_chat_id="-100"))
    try:
        telegram = runtime.recursos_extra[0]

        async def enviar(texto):
            return False, "http_500"

        monkeypatch.setattr(telegram, "enviar", enviar)
        await runtime.aplicacion.salud.avisar("hola")
        assert "No se pudo avisar por Telegram el estado de la IA (http_500)" in caplog.text
    finally:
        await runtime.close()


# --- ciclo de vida -----------------------------------------------------------------------------


class _Recurso:
    def __init__(self, falla=False):
        self.eventos, self.falla = [], falla

    async def close(self, *a):
        self.eventos.append("close")
        if self.falla:
            raise RuntimeError("secreto-123")

    async def iniciar(self):
        self.eventos.append("iniciar")

    async def start(self):
        self.eventos.append("start")

    async def inicializar(self):
        self.eventos.append("inicializar")

    async def recuperar_interrumpidos(self):
        self.eventos.append("recuperar")

    async def registrar_webhook(self, url):
        self.eventos.append(url)
        return True, ""


class _Consumidor(_Recurso):
    def iniciar(self):
        self.eventos.append("iniciar")


def _runtime(**extra) -> MetaRuntime:
    return MetaRuntime(_Recurso(), _Recurso(), {}, {}, _Consumidor(), **extra)


async def test_start_solo_con_mensajes_directos_inicia_lo_basico():
    runtime = _runtime()
    await runtime.start()
    assert runtime.store.eventos == ["inicializar", "recuperar"]
    assert runtime.consumidor.eventos == ["iniciar"] and runtime.aplicacion.eventos == ["start"]


async def test_start_con_todo_activo_inicia_comentarios_avisos_publicaciones_y_webhook():
    runtime = _runtime(
        comentarios=_Recurso(), consumidor_comentarios=_Consumidor(), avisos_moderacion=_Recurso(),
        publicaciones=_Recurso(), despachador=_Recurso(), webhook_telegram="https://x/telegram/webhook",
    )
    await runtime.start()
    assert runtime.comentarios.eventos == ["inicializar", "recuperar"]
    assert runtime.consumidor_comentarios.eventos == ["iniciar"]
    assert runtime.avisos_moderacion.eventos == ["recuperar"]
    assert runtime.publicaciones.eventos == ["iniciar"]
    assert runtime.despachador.eventos == ["https://x/telegram/webhook"]
    assert (runtime.webhook_telegram_ok, runtime.webhook_telegram_motivo) == (True, "")


async def test_detener_consumidores_cuando_uno_falla_lo_registra_sin_el_mensaje(caplog):
    runtime = _runtime(consumidor_comentarios=_Recurso(falla=True))
    runtime.consumidor = _Recurso()
    await runtime.detener_consumidores()
    assert "Error al detener un consumidor Meta (RuntimeError)" in caplog.text
    assert "secreto-123" not in caplog.text


async def test_close_cuando_un_recurso_falla_cierra_el_resto_sin_filtrar_el_mensaje(caplog):
    malo, bueno = _Recurso(falla=True), _Recurso()
    runtime = _runtime(publicaciones=malo, recursos_extra=(bueno,))
    await runtime.close()
    assert bueno.eventos == ["close"] and runtime.store.eventos == ["close"]
    assert "Error al cerrar adaptador Meta (RuntimeError)" in caplog.text
    assert "secreto-123" not in caplog.text


def _completo(tmp_path) -> MetaRuntime:
    return build_meta_runtime(_ajustes(
        tmp_path, **_instagram(meta_comentarios_enabled=True, meta_publicaciones_enabled=True),
        telegram_bot_token="123:abc", telegram_chat_id="-100", public_base_url="https://x.org",
    ))


async def test_aviso_de_salud_cuando_telegram_envia_no_registra_nada(tmp_path, monkeypatch, caplog):
    runtime = build_meta_runtime(_ajustes(tmp_path, telegram_bot_token="123:abc", telegram_chat_id="-100"))
    try:
        async def enviar(texto):
            return True, ""

        monkeypatch.setattr(runtime.recursos_extra[0], "enviar", enviar)
        await runtime.aplicacion.salud.avisar("hola")
        assert "No se pudo avisar" not in caplog.text
    finally:
        await runtime.close()


async def test_clasificar_publicacion_sin_epigrafe_devuelve_vacio_y_con_epigrafe_busca_programas(tmp_path):
    from helpers import RepoProgramas, resumen

    from asistente.infrastructure.meta.models import PublicacionMeta

    runtime = _completo(tmp_path)
    try:
        clasificar = runtime.consumidor_comentarios.atender._clasificar
        instagram = runtime.clientes["instagram"]
        respuestas = iter([None, PublicacionMeta("1", "", "", "", ""), PublicacionMeta("1", "Maestría en Educación", "", "", "")])

        async def obtener(identificador, **kw):
            return next(respuestas)

        async def listar():
            return await RepoProgramas([resumen(7, "Maestría en Educación", "maestria")]).listar()

        instagram.obtener_publicacion = obtener
        runtime.consumidor.programas.listar = listar
        assert await clasificar("1") == []
        assert await clasificar("1") == []
        assert await clasificar("1") == ["Maestría en Educación"]
    finally:
        await runtime.close()


async def test_etiquetas_de_comentarios_registran_la_interaccion_y_devuelven_los_vinculos(tmp_path):
    runtime = _completo(tmp_path)
    try:
        llamadas = []

        async def registrar(publicacion_id, verificar=False):
            llamadas.append(publicacion_id)

        runtime.publicaciones.registrar_interaccion = registrar
        vinculos = await runtime.consumidor_comentarios.atender._etiquetas("123")
        assert llamadas == ["123"] and vinculos is not None
    finally:
        await runtime.close()


@pytest.mark.parametrize(("cuenta", "con_anuncios"), [("act_9", True), ("", False)])
async def test_el_barrido_suma_los_anuncios_solo_con_token_y_cuenta_publicitaria(tmp_path, cuenta, con_anuncios):
    runtime = build_meta_runtime(_ajustes(
        tmp_path, **_instagram(meta_publicaciones_enabled=True),
        telegram_bot_token="123:abc", telegram_chat_id="-100", public_base_url="https://x.org",
        meta_ads_access_token="tok-ads", meta_ads_account_id=cuenta,
    ))
    try:
        assert (runtime.publicaciones.anuncios is not None) is con_anuncios
    finally:
        await runtime.close()
