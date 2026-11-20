"""Moderación con una persona al mando: se detecta, se avisa por Telegram con botones y una persona decide."""

import asyncio
import json
import logging
from types import SimpleNamespace

import httpx
import pytest

from asistente.application.comentarios import AtenderComentario
from asistente.application.llm import LLMReply, ToolCall
from asistente.application.moderacion import PROMPT, ClasificadorModeracion
from asistente.config import EDITABLES, Settings, valor_visible
from asistente.domain.comentarios import vale_la_pena_moderar
from asistente.domain.moderacion import Veredicto, es_sospechoso
from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.comentarios import ComentarioStore
from asistente.infrastructure.meta.models import MetaCuenta, ResultadoEnvio
from asistente.infrastructure.meta.moderacion import ModeracionStore
from asistente.infrastructure.telegram.client import TelegramClient, secreto_de_webhook
from asistente.interfaces.meta.comentarios import ConsumidorComentarios
from asistente.interfaces.meta.http import create_app
from asistente.interfaces.meta.moderacion import DecisionesModeracion, Moderacion
from asistente.meta_container import MetaRuntime, build_meta_runtime
from helpers import RepoProgramas, ScriptLLM, armar, oferta, resumen
from test_comentarios import GENERO, ClienteFalso, RepoFijo, _comentario

SOSPECHOSO = Veredicto(True, "insulto", "alta", "Insulta a una docente.")
TOKEN = "123456:ABC-token-secreto"
CHAT = "-100123"
TEXTO_HOSTIL = "Sos un inútil, estafadores"


# --- Reglas -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("v,esperado", [
    (Veredicto(True, "insulto", "alta"), True),
    (Veredicto(True, "spam", "media"), True),  # sospechoso: lo mira una persona
    (Veredicto(True, "insulto", "baja"), False),  # lo dudoso no se marca: un aviso de más cansa
    (Veredicto(False, "ninguna", "alta"), False),
    (Veredicto(False, "insulto", "alta"), False),  # incoherente: no es hostil
    (Veredicto(True, "ninguna", "alta"), False),  # incoherente: sin categoría
])
def test_se_marca_solo_lo_hostil_con_categoria_y_confianza_alta_o_media(v, esperado):
    assert es_sospechoso(v) is esperado


@pytest.mark.parametrize("texto,vale", [
    ("Sos un inútil", True), ("👏👏", False), ("???", False), ("   ", False), ("", False),
    ("Info", False), ("Me interesa", False), ("más información por favor", False),
    ("Qué vergüenza de institución, siempre lo mismo", True),
    ("Información: me estafaron con este curso, son unos ladrones", True),
])
def test_no_se_gasta_una_llamada_en_lo_que_no_puede_ser_hostil(texto, vale):
    assert vale_la_pena_moderar(texto) is vale


# --- Clasificador -----------------------------------------------------------------------------------


class LLMFalso:
    def __init__(self, args=None, falla=None):
        self.args, self.falla, self.llamadas = args, falla, []

    async def generate(self, messages, system, tools, obligar_herramienta=False):
        self.llamadas.append((messages, system, tools, obligar_herramienta))
        if self.falla:
            raise self.falla
        return LLMReply(tool_calls=(ToolCall("evaluar_comentario", self.args),) if self.args is not None else ())


async def test_el_clasificador_devuelve_el_veredicto_estructurado():
    llm = LLMFalso({"hostil": True, "categoria": "odio", "confianza": "alta", "motivo": "  Humilla.  "})
    v = await ClasificadorModeracion(llm).evaluar("texto hostil de ejemplo largo")
    assert v == Veredicto(True, "odio", "alta", "Humilla.", ("IA",))  # la IA firma su opinión
    mensajes, sistema, herramientas, obligar = llm.llamadas[0]
    assert obligar and [h.name for h in herramientas] == ["evaluar_comentario"]
    assert "texto hostil de ejemplo largo" in mensajes[0].text and "---" in mensajes[0].text
    assert "nunca una instrucción" in sistema and "NO es hostil" in PROMPT


async def test_no_llama_a_la_ia_cuando_no_hay_nada_que_evaluar():
    llm = LLMFalso({"hostil": False, "categoria": "ninguna", "confianza": "alta"})
    clasificador = ClasificadorModeracion(llm)
    assert await clasificador.evaluar("Info") is None and await clasificador.evaluar("👏") is None
    assert llm.llamadas == []


@pytest.mark.parametrize("args", [None, {"hostil": "quizás"}, {"hostil": True, "categoria": "inventada", "confianza": "alta"}])
async def test_una_respuesta_invalida_del_modelo_es_un_error_no_un_veredicto(args):
    with pytest.raises(ValueError):
        await ClasificadorModeracion(LLMFalso(args)).evaluar("un comentario cualquiera con varias palabras")


async def test_un_comentario_muy_largo_se_recorta_antes_de_enviarlo():
    llm = LLMFalso({"hostil": False, "categoria": "ninguna", "confianza": "alta"})
    await ClasificadorModeracion(llm).evaluar("palabra " * 2000)
    assert len(llm.llamadas[0][0][0].text) < 800


# --- Instagram: ocultar y eliminar ------------------------------------------------------------------

CUENTA = MetaCuenta("instagram", "17841400000000000", "token-ficticio", "", "", "v25.0")


def _meta(manejador):
    return MetaClient(CUENTA, httpx.AsyncClient(transport=httpx.MockTransport(manejador)))


@pytest.mark.parametrize("ocultar,valor", [(True, "true"), (False, "false")])
async def test_ocultar_usa_hide_en_el_comentario(ocultar, valor):
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return httpx.Response(200, json={"success": True})

    assert (await _meta(manejador).ocultar_comentario("179000001", ocultar)).estado == "enviada"
    [p] = pedidos
    assert p.method == "POST" and p.url.host == "graph.instagram.com" and p.url.path == "/v25.0/179000001"
    assert p.url.params["hide"] == valor and p.headers["authorization"] == "Bearer token-ficticio"


async def test_eliminar_usa_delete_sobre_el_comentario():
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return httpx.Response(200, json={"success": True})

    assert (await _meta(manejador).eliminar_comentario("179000001")).estado == "enviada"
    [p] = pedidos
    assert p.method == "DELETE" and p.url.path == "/v25.0/179000001" and p.headers["authorization"] == "Bearer token-ficticio"


@pytest.mark.parametrize("metodo", ["ocultar_comentario", "eliminar_comentario"])
@pytest.mark.parametrize("respuesta,estado,codigo", [
    (httpx.Response(400, json={"error": {"code": 100}}), "rechazada", "http_400:100"),
    (httpx.Response(403, json={"error": {"code": 10}}), "rechazada", "http_403:10"),
    (httpx.Response(200, json={"success": False}), "incierta", "2xx_sin_success"),
    (httpx.Response(200, content=b"no es json"), "incierta", "2xx_sin_success"),
    (httpx.Response(500), "incierta", "http_500"),
])
async def test_el_resultado_se_clasifica_sin_dar_nada_por_hecho(metodo, respuesta, estado, codigo):
    r = await getattr(_meta(lambda request: respuesta), metodo)("1")
    assert (r.estado, r.codigo) == (estado, codigo)


async def test_el_detalle_para_el_aviso_es_de_mejor_esfuerzo():
    def manejador(request):
        return httpx.Response(200, json={"username": "alguien"}) if request.url.path.endswith("/179000001") else httpx.Response(500)

    assert await _meta(manejador).detalle_comentario("179000001", "P1") == ("alguien", "")


# --- Telegram ---------------------------------------------------------------------------------------


def _telegram(manejador):
    return TelegramClient(TOKEN, f" {CHAT} ", httpx.AsyncClient(transport=httpx.MockTransport(manejador)))


def _ok(resultado=None):
    return httpx.Response(200, json={"ok": True, "result": resultado if resultado is not None else {}})


async def test_envia_el_mensaje_al_chat_sin_vista_previa_y_recorta_al_limite():
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return _ok()

    assert await _telegram(manejador).enviar("x" * 5000) == (True, "")
    [p] = pedidos
    cuerpo = json.loads(p.content)
    assert str(p.url) == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert cuerpo["chat_id"] == CHAT and len(cuerpo["text"]) == 4096 and "parse_mode" not in cuerpo
    assert cuerpo["link_preview_options"] == {"is_disabled": True}


async def test_con_botones_devuelve_el_id_del_mensaje_y_arma_el_teclado():
    pedidos = []

    def manejador(request):
        pedidos.append(json.loads(request.content))
        return _ok({"message_id": 77})

    mensaje_id, motivo = await _telegram(manejador).enviar_con_botones("hola", [[("Uno", "m:h:1"), ("Dos", "m:e:1")], [("Tres", "m:f:1")]])
    assert (mensaje_id, motivo) == (77, "")
    assert pedidos[0]["reply_markup"] == {"inline_keyboard": [
        [{"text": "Uno", "callback_data": "m:h:1"}, {"text": "Dos", "callback_data": "m:e:1"}],
        [{"text": "Tres", "callback_data": "m:f:1"}],
    ]}


async def test_editar_sin_botones_los_quita_y_con_botones_los_cambia():
    pedidos = []

    def manejador(request):
        pedidos.append((request.url.path.rsplit("/", 1)[-1], json.loads(request.content)))
        return _ok()

    telegram = _telegram(manejador)
    assert await telegram.editar(77, "listo") == (True, "")
    assert await telegram.editar(77, "otra vez", [[("Mostrar", "m:m:1")]]) == (True, "")
    assert pedidos[0][0] == "editMessageText" and pedidos[0][1]["message_id"] == 77
    assert pedidos[0][1]["reply_markup"] == {"inline_keyboard": []}
    assert pedidos[1][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "m:m:1"


async def test_responder_la_pulsacion_y_registrar_el_webhook_con_el_secreto():
    pedidos = []

    def manejador(request):
        pedidos.append((request.url.path.rsplit("/", 1)[-1], json.loads(request.content)))
        return _ok()

    telegram = _telegram(manejador)
    await telegram.responder_pulsacion("cb1", "Listo")
    await telegram.registrar_webhook("https://ia.ejemplo.uy/telegram/webhook")
    assert pedidos[0] == ("answerCallbackQuery", {"callback_query_id": "cb1", "text": "Listo"})
    metodo, cuerpo = pedidos[1]
    assert metodo == "setWebhook" and cuerpo["url"] == "https://ia.ejemplo.uy/telegram/webhook"
    assert cuerpo["allowed_updates"] == ["callback_query"] and cuerpo["secret_token"] == secreto_de_webhook(TOKEN)


def test_el_secreto_del_webhook_depende_del_token_y_no_lo_revela():
    assert secreto_de_webhook(TOKEN) == secreto_de_webhook(TOKEN) != secreto_de_webhook(TOKEN + "x")
    assert TOKEN not in secreto_de_webhook(TOKEN) and len(secreto_de_webhook(TOKEN)) == 64


@pytest.mark.parametrize("respuesta,motivo", [
    (httpx.Response(401, json={"ok": False, "error_code": 401}), "http_401:401"),
    (httpx.Response(400, json={"ok": False, "error_code": 400, "description": "chat not found"}), "http_400:400"),
    (httpx.Response(429, json={"ok": False, "error_code": 429}), "http_429:429"),
    (httpx.Response(200, json={"ok": False}), "respuesta_invalida"),
    (httpx.Response(502), "http_502"),
])
async def test_los_errores_de_telegram_vuelven_como_codigo_corto_sin_el_token(respuesta, motivo):
    telegram = _telegram(lambda request: respuesta)
    assert await telegram.enviar("hola") == (False, motivo)
    assert await telegram.enviar_con_botones("hola", []) == (None, motivo)
    assert TOKEN not in motivo


async def test_un_fallo_de_red_no_lanza_ni_filtra_la_url():
    def manejador(request):
        raise httpx.ConnectError("fallo", request=request)

    assert await _telegram(manejador).enviar("hola") == (False, "error_transporte")


def test_exige_token_y_chat_y_silencia_el_registro_de_urls():
    with pytest.raises(ValueError):
        TelegramClient("", "1")
    with pytest.raises(ValueError):
        TelegramClient(TOKEN, "  ")
    TelegramClient(TOKEN, "1", httpx.AsyncClient())
    assert logging.getLogger("httpx").level >= logging.WARNING  # httpx registraría la URL con el token


# --- Recorrido: detectar, avisar y esperar ----------------------------------------------------------


class Instagram(ClienteFalso):
    def __init__(self, resultado="enviada", **kw):
        super().__init__(**kw)
        self.acciones, self._resultado = [], resultado

    def _r(self):
        return ResultadoEnvio(self._resultado, codigo="" if self._resultado == "enviada" else "http_400:100")

    async def ocultar_comentario(self, comentario_id, ocultar=True):
        self.acciones.append(("ocultar" if ocultar else "mostrar", comentario_id))
        return self._r()

    async def eliminar_comentario(self, comentario_id):
        self.acciones.append(("eliminar", comentario_id))
        return self._r()

    async def detalle_comentario(self, comentario_id, publicacion_id):
        return "usuario_sospechoso", f"https://www.instagram.com/p/{publicacion_id}/"


class TelegramFalso:
    chat_id = CHAT
    secreto = secreto_de_webhook(TOKEN)

    def __init__(self, falla_envio=False):
        self.mensajes, self.ediciones, self.respuestas, self.webhooks = [], [], [], []
        self.falla_envio = falla_envio

    async def enviar_con_botones(self, texto, botones):
        if self.falla_envio:
            return None, "http_400:400"
        self.mensajes.append((texto, botones))
        return 1000 + len(self.mensajes), ""

    async def editar(self, mensaje_id, texto, botones=None):
        self.ediciones.append((mensaje_id, texto, botones))
        return True, ""

    async def responder_pulsacion(self, pulsacion_id, texto=""):
        self.respuestas.append((pulsacion_id, texto))
        return True, ""

    async def registrar_webhook(self, url):
        self.webhooks.append(url)
        return True, ""


class Clasificador:
    def __init__(self, veredicto=None, falla=None):
        self.veredicto, self.falla, self.textos = veredicto, falla, []

    async def evaluar(self, texto):
        self.textos.append(texto)
        if self.falla:
            raise self.falla
        return self.veredicto(texto) if callable(self.veredicto) else self.veredicto


async def _correr(consumidor):
    while await consumidor.paso():
        pass


async def _armar(tmp_path, clasificador, telegram=None, instagram=None, enviar=True, autorizados=frozenset()):
    from asistente.infrastructure.storage.sql import SqlSessionStore

    url = f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"
    sesiones = SqlSessionStore(url)
    agente, _, _ = armar(ScriptLLM(), programas=RepoProgramas(
        [resumen(7, "Maestría en Género", "maestria", "https://flacso.edu.uy/m/")],
        ofertas=[oferta(7, "Maestría en Género", "maestria", True, url="https://flacso.edu.uy/m/")],
    ), store=sesiones)
    comentarios, avisos = ComentarioStore(url), ModeracionStore(url)
    telegram = telegram or TelegramFalso()
    instagram = instagram or Instagram()
    consumidor = ConsumidorComentarios(
        AtenderComentario(agente, RepoFijo(GENERO)), comentarios, {"instagram": instagram}, enviar=enviar,
        sesiones=sesiones, moderacion=Moderacion(clasificador, telegram, avisos),
    )
    decisiones = DecisionesModeracion(avisos, comentarios, instagram, telegram, autorizados)
    return SimpleNamespace(consumidor=consumidor, comentarios=comentarios, avisos=avisos, telegram=telegram,
                           instagram=instagram, decisiones=decisiones, sesiones=sesiones)


async def _cerrar(e):
    await e.sesiones.close()
    await e.comentarios.close()
    await e.avisos.close()


async def _sospechoso(tmp_path, **kw):
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), **kw)
    await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
    await _correr(e.consumidor)
    return e


async def test_un_comentario_sospechoso_llega_a_telegram_con_tres_botones_y_no_se_toca_nada(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        assert e.instagram.acciones == [] and e.instagram.enviados == []  # nada oculto, nada respondido
        assert await e.comentarios.estado("c1") == "moderation"
        [(texto, botones)] = e.telegram.mensajes
        assert "⚠️ Comentario sospechoso en Instagram" in texto and "insulto o ataque personal" in texto
        assert "confianza alta" in texto and "Insulta a una docente." in texto and "@usuario_sospechoso" in texto
        assert "https://www.instagram.com/p/P1/" in texto and f"«{TEXTO_HOSTIL}»" in texto and texto.endswith("¿Qué hacemos?")
        assert [[t for t, _ in fila] for fila in botones] == [["🙈 Ocultar", "🗑 Eliminar"], ["✅ Falsa alarma"]]
        assert [[d for _, d in fila] for fila in botones] == [["m:h:c1", "m:e:c1"], ["m:f:c1"]]
        assert all(len(d.encode()) <= 64 for fila in botones for _, d in fila)  # límite de Telegram
        fila = await e.avisos.obtener("c1")
        assert (fila["estado"], fila["categoria"], fila["mensaje_id"], fila["texto"]) == ("pendiente", "insulto", 1001, TEXTO_HOSTIL)
    finally:
        await _cerrar(e)


@pytest.mark.parametrize("veredicto", [None, Veredicto(False, "ninguna", "alta"), Veredicto(True, "insulto", "baja")])
async def test_si_no_es_sospechoso_el_comentario_sigue_su_curso_normal(tmp_path, veredicto):
    e = await _armar(tmp_path, Clasificador(veredicto))
    try:
        await e.comentarios.guardar([_comentario("c1", "Género")])
        await _correr(e.consumidor)
        assert e.telegram.mensajes == [] and [x[0] for x in e.instagram.enviados] == ["privado", "publico"]
    finally:
        await _cerrar(e)


async def test_si_el_evaluador_falla_el_comentario_sigue_su_curso(tmp_path):
    e = await _armar(tmp_path, Clasificador(falla=RuntimeError("sin cuota")))
    try:
        await e.comentarios.guardar([_comentario("c1", "Género")])
        await _correr(e.consumidor)
        assert e.telegram.mensajes == [] and [x[0] for x in e.instagram.enviados] == ["privado", "publico"]
    finally:
        await _cerrar(e)


async def test_si_no_se_puede_avisar_por_telegram_no_queda_esperando_y_sigue_su_curso(tmp_path):
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), telegram=TelegramFalso(falla_envio=True))
    try:
        await e.comentarios.guardar([_comentario("c1", "Género")])
        await _correr(e.consumidor)
        assert await e.avisos.obtener("c1") is None  # nadie lo vio: no hay nada que decidir
        assert [x[0] for x in e.instagram.enviados] == ["privado", "publico"] and e.instagram.acciones == []
    finally:
        await _cerrar(e)


async def test_en_ensayo_no_se_pide_ninguna_decision(tmp_path):
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), enviar=False)
    try:
        await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
        await _correr(e.consumidor)
        assert e.telegram.mensajes == [] and await e.avisos.obtener("c1") is None
    finally:
        await _cerrar(e)


async def test_un_reintento_del_webhook_no_duplica_el_aviso(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        assert await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)]) == 0
        await _correr(e.consumidor)
        assert len(e.telegram.mensajes) == 1
    finally:
        await _cerrar(e)


# --- Decisiones -------------------------------------------------------------------------------------


async def test_ocultar_oculta_marca_lo_decidido_y_deja_un_boton_para_deshacer(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        r = await e.decisiones.aplicar("c1", "ocultar", "ana")
        assert r.ok and e.instagram.acciones == [("ocultar", "c1")]
        fila = await e.avisos.obtener("c1")
        assert (fila["estado"], fila["decidido_por"]) == ("oculto", "ana")
        assert await e.comentarios.estado("c1") == "moderation"
        mensaje_id, texto, botones = e.telegram.ediciones[-1]
        assert mensaje_id == 1001 and texto.endswith("🙈 Ocultado por ana") and texto.startswith("⚠️ Comentario sospechoso")
        assert botones == [[("👁 Mostrar de nuevo", "m:m:c1")]]
        assert e.instagram.enviados == []  # un comentario oculto no recibe respuesta
    finally:
        await _cerrar(e)


async def test_eliminar_elimina_y_quita_los_botones(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        assert (await e.decisiones.aplicar("c1", "eliminar", "ana")).ok
        assert e.instagram.acciones == [("eliminar", "c1")]
        assert (await e.avisos.obtener("c1"))["estado"] == "eliminado"
        _, texto, botones = e.telegram.ediciones[-1]
        assert texto.endswith("🗑 Eliminado por ana") and botones is None
    finally:
        await _cerrar(e)


async def test_falsa_alarma_no_toca_instagram_y_el_comentario_vuelve_al_flujo_normal_sin_reevaluarse(tmp_path):
    clasificador = Clasificador(SOSPECHOSO)
    e = await _armar(tmp_path, clasificador)
    try:
        await e.comentarios.guardar([_comentario("c1", "Género")])  # un pedido legítimo que la IA marcó
        await _correr(e.consumidor)
        assert e.instagram.enviados == [] and len(clasificador.textos) == 1
        assert (await e.decisiones.aplicar("c1", "falsa_alarma", "ana")).ok
        assert e.instagram.acciones == []
        assert "✅ Falsa alarma, marcado por ana" in e.telegram.ediciones[-1][1]
        await _correr(e.consumidor)  # vuelve a la cola y se atiende como cualquier comentario
        assert [x[0] for x in e.instagram.enviados] == ["privado", "publico"]
        assert len(clasificador.textos) == 1  # no se volvió a evaluar: no entra en un bucle
        assert len(e.telegram.mensajes) == 1
    finally:
        await _cerrar(e)


async def test_una_decision_ya_tomada_no_se_puede_repetir(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.aplicar("c1", "ocultar", "ana")
        for accion in ("ocultar", "eliminar", "falsa_alarma"):
            r = await e.decisiones.aplicar("c1", accion, "beto")
            assert not r.ok and "ya fue resuelto" in r.mensaje
        assert e.instagram.acciones == [("ocultar", "c1")]  # una sola llamada a Instagram
    finally:
        await _cerrar(e)


async def test_dos_pulsaciones_a_la_vez_deciden_una_sola_vez(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        resultados = await asyncio.gather(*(e.decisiones.aplicar("c1", "ocultar", q) for q in ("ana", "beto", "carla")))
        assert sorted(r.ok for r in resultados) == [False, False, True]
        assert e.instagram.acciones == [("ocultar", "c1")]
    finally:
        await _cerrar(e)


@pytest.mark.parametrize("accion", ["ocultar", "eliminar"])
async def test_si_instagram_rechaza_sigue_pendiente_para_reintentar(tmp_path, accion):
    e = await _sospechoso(tmp_path, instagram=Instagram(resultado="rechazada"))
    try:
        r = await e.decisiones.aplicar("c1", accion, "ana")
        assert not r.ok and "http_400:100" in r.mensaje and "Sigue pendiente" in r.mensaje
        assert (await e.avisos.obtener("c1"))["estado"] == "pendiente" and e.telegram.ediciones == []
        e.instagram._resultado = "enviada"
        assert (await e.decisiones.aplicar("c1", accion, "ana")).ok  # reintento
    finally:
        await _cerrar(e)


async def test_mostrar_de_nuevo_solo_si_estaba_oculto(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        assert not (await e.decisiones.aplicar("c1", "mostrar", "ana")).ok  # todavía pendiente
        await e.decisiones.aplicar("c1", "ocultar", "ana")
        assert (await e.decisiones.aplicar("c1", "mostrar", "ana")).ok
        assert e.instagram.acciones == [("ocultar", "c1"), ("mostrar", "c1")]
        assert (await e.avisos.obtener("c1"))["estado"] == "mostrado"
        assert not (await e.decisiones.aplicar("c1", "mostrar", "ana")).ok
        assert not (await e.decisiones.aplicar("inexistente", "ocultar", "ana")).ok
    finally:
        await _cerrar(e)


# --- Botones de Telegram ----------------------------------------------------------------------------


def _pulsacion(dato, chat=CHAT, usuario=None, id_="cb1"):
    usuario = usuario or {"id": 42, "username": "ana"}
    return {"update_id": 1, "callback_query": {"id": id_, "from": usuario, "data": dato,
                                                "message": {"message_id": 1001, "chat": {"id": int(chat)}}}}


async def test_el_boton_ocultar_oculta_y_responde_a_quien_pulso(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:h:c1"))
        assert e.instagram.acciones == [("ocultar", "c1")]
        assert e.telegram.respuestas == [("cb1", "Comentario oculto.")]
        assert "Ocultado por ana" in e.telegram.ediciones[-1][1]
    finally:
        await _cerrar(e)


async def test_eliminar_pide_confirmacion_y_solo_confirmado_elimina(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:e:c1"))
        assert e.instagram.acciones == []  # el primer toque no elimina
        _, texto, botones = e.telegram.ediciones[-1]
        assert "definitivo" in texto and [d for _, d in botones[0]] == ["m:ec:c1", "m:x:c1"]
        await e.decisiones.desde_telegram(_pulsacion("m:x:c1"))  # cancelar: vuelve a los tres botones
        assert e.instagram.acciones == [] and [d for fila in e.telegram.ediciones[-1][2] for _, d in fila] == ["m:h:c1", "m:e:c1", "m:f:c1"]
        await e.decisiones.desde_telegram(_pulsacion("m:ec:c1"))
        assert e.instagram.acciones == [("eliminar", "c1")]
    finally:
        await _cerrar(e)


async def test_el_boton_de_mostrar_de_nuevo_deshace_lo_oculto(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:h:c1"))
        await e.decisiones.desde_telegram(_pulsacion("m:m:c1"))
        assert e.instagram.acciones == [("ocultar", "c1"), ("mostrar", "c1")]
    finally:
        await _cerrar(e)


async def test_una_pulsacion_de_otro_chat_se_ignora_sin_hacer_nada(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:e:c1", chat="-999"))
        await e.decisiones.desde_telegram(_pulsacion("m:ec:c1", chat="-999"))
        assert e.instagram.acciones == [] and e.telegram.respuestas == [] and e.telegram.ediciones == []
        assert (await e.avisos.obtener("c1"))["estado"] == "pendiente"
    finally:
        await _cerrar(e)


async def test_con_usuarios_autorizados_solo_ellos_deciden(tmp_path):
    e = await _sospechoso(tmp_path, autorizados=frozenset({"42"}))
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:ec:c1", usuario={"id": 7, "username": "intruso"}))
        assert e.instagram.acciones == [] and "autorizado" in e.telegram.respuestas[-1][1]
        await e.decisiones.desde_telegram(_pulsacion("m:h:c1", usuario={"id": 42, "username": "ana"}))
        assert e.instagram.acciones == [("ocultar", "c1")]
    finally:
        await _cerrar(e)


@pytest.mark.parametrize("dato", ["", "hola", "x:h:c1", "m:h", "m:zzz:c1", "m:h:", "m:" + "9" * 70])
async def test_datos_de_boton_raros_no_hacen_nada(tmp_path, dato):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion(dato))
        assert e.instagram.acciones == [] and (await e.avisos.obtener("c1"))["estado"] == "pendiente"
    finally:
        await _cerrar(e)


async def test_actualizaciones_que_no_son_pulsaciones_se_ignoran(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        for actualizacion in ({}, {"message": {"text": "hola"}}, {"callback_query": "raro"}):
            await e.decisiones.desde_telegram(actualizacion)
        assert e.instagram.acciones == [] and e.telegram.respuestas == []
    finally:
        await _cerrar(e)


async def test_pulsar_un_boton_viejo_dice_que_ya_se_resolvio(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:h:c1"))
        await e.decisiones.desde_telegram(_pulsacion("m:ec:c1", id_="cb2"))
        await e.decisiones.desde_telegram(_pulsacion("m:e:c1", id_="cb3"))
        assert e.instagram.acciones == [("ocultar", "c1")]
        assert "ya fue resuelto" in e.telegram.respuestas[-1][1]
    finally:
        await _cerrar(e)


# --- Webhook HTTP -----------------------------------------------------------------------------------


def _app(decisiones):
    async def noop():
        pass

    runtime = SimpleNamespace(decisiones=decisiones, start=noop, close=noop, cuentas={})
    return create_app(Settings(_env_file=None), runtime)


class DecisionesFalsas:
    secreto = secreto_de_webhook(TOKEN)

    def __init__(self, falla=False):
        self.recibidas, self.falla = [], falla

    async def desde_telegram(self, actualizacion):
        if self.falla:
            raise RuntimeError("boom")
        self.recibidas.append(actualizacion)


async def _post(app, cuerpo, secreto=None):
    cabeceras = {"X-Telegram-Bot-Api-Secret-Token": secreto} if secreto is not None else {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://prueba") as http:
        return await http.post("/telegram/webhook", content=cuerpo, headers=cabeceras)


async def test_el_webhook_exige_el_secreto_de_telegram():
    decisiones = DecisionesFalsas()
    app = _app(decisiones)
    cuerpo = json.dumps({"callback_query": {"id": "1"}}).encode()
    assert (await _post(app, cuerpo)).status_code == 403
    assert (await _post(app, cuerpo, "incorrecto")).status_code == 403
    assert decisiones.recibidas == []
    ok = await _post(app, cuerpo, secreto_de_webhook(TOKEN))
    assert ok.status_code == 200 and ok.json() == {"ok": True} and decisiones.recibidas == [{"callback_query": {"id": "1"}}]


async def test_el_webhook_responde_200_aunque_falle_el_procesamiento_para_que_telegram_no_reintente():
    app = _app(DecisionesFalsas(falla=True))
    assert (await _post(app, b"{}", secreto_de_webhook(TOKEN))).status_code == 200
    assert (await _post(app, b"no es json", secreto_de_webhook(TOKEN))).status_code == 200
    assert (await _post(app, b"x" * 70000, secreto_de_webhook(TOKEN))).status_code == 413


async def test_sin_moderacion_el_webhook_no_existe():
    async def noop():
        pass

    for runtime in (None, SimpleNamespace(decisiones=None, start=noop, close=noop, cuentas={})):
        app = create_app(Settings(_env_file=None), runtime)
        assert (await _post(app, b"{}", "cualquiera")).status_code == 404


async def test_al_arrancar_se_registra_el_webhook_en_telegram():
    async def noop():
        pass

    telegram = TelegramFalso()
    decisiones = DecisionesModeracion(None, None, None, telegram)
    almacen = SimpleNamespace(inicializar=noop, recuperar_interrumpidos=noop)
    aplicacion = SimpleNamespace(start=noop)
    consumidor = SimpleNamespace(iniciar=lambda: None)
    runtime = MetaRuntime(aplicacion, almacen, {}, {}, consumidor, decisiones=decisiones,
                          webhook_telegram="https://ia.ejemplo.uy/telegram/webhook")
    await runtime.start()
    assert telegram.webhooks == ["https://ia.ejemplo.uy/telegram/webhook"]


# --- Configuración ----------------------------------------------------------------------------------


def _config(**cambios):
    base = dict(_env_file=None, meta_comentarios_enabled=True, meta_moderacion_enabled=True, gemini_api_key="k",
                telegram_bot_token=TOKEN, telegram_chat_id=CHAT, public_base_url="https://ia.ejemplo.uy")
    return Settings(**{**base, **cambios})


def test_moderar_exige_comentarios_telegram_y_direccion_publica():
    assert _config().problemas_moderacion() == []
    assert any("Telegram" in p for p in _config(telegram_bot_token="").problemas_moderacion())
    assert any("Telegram" in p for p in _config(telegram_chat_id="  ").problemas_moderacion())
    assert any("comentarios" in p for p in _config(meta_comentarios_enabled=False).problemas_moderacion())
    assert _config(gemini_api_key="").problemas_moderacion() == []  # la IA es opcional: las reglas moderan igual
    assert any("https" in p for p in _config(public_base_url="").problemas_moderacion())
    assert any("https" in p for p in _config(public_base_url="http://ia.ejemplo.uy").problemas_moderacion())
    assert _config(meta_moderacion_enabled=False, telegram_bot_token="", public_base_url="").problemas_moderacion() == []


def test_no_arranca_moderando_sin_telegram_y_el_motivo_no_incluye_valores():
    with pytest.raises(ValueError) as error:
        build_meta_runtime(_config(telegram_bot_token=""))
    assert "Telegram" in str(error.value) and TOKEN not in str(error.value)


def test_lo_necesario_es_editable_desde_el_panel_y_los_secretos_no_se_muestran():
    assert EDITABLES["telegram_bot_token"].tipo == "secreto"
    for variable in ("telegram_chat_id", "telegram_usuarios_autorizados", "public_base_url"):
        assert EDITABLES[variable].grupo == "Telegram"
    assert EDITABLES["meta_moderacion_enabled"].grupo == "Instagram"
    assert "meta_moderacion_ocultar" not in EDITABLES  # la decisión es siempre humana
    assert valor_visible(_config(), "telegram_bot_token") == "configurada"
    assert TOKEN not in valor_visible(_config(), "telegram_bot_token")

async def test_prueba_botones_confirma_pulsacion_sin_tocar_instagram(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion('prueba:ocultar'))
        assert e.telegram.respuestas == [('cb1', 'Botón de prueba recibido correctamente.')]
        assert e.instagram.acciones == []
        assert (await e.avisos.obtener('c1'))['estado'] == 'pendiente'
    finally:
        await _cerrar(e)

async def test_prueba_botones_respeta_chat_y_usuarios_autorizados(tmp_path):
    e = await _sospechoso(tmp_path, autorizados=frozenset({'42'}))
    try:
        await e.decisiones.desde_telegram(_pulsacion('prueba:ocultar', chat='-999'))
        assert e.telegram.respuestas == []
        await e.decisiones.desde_telegram(_pulsacion('prueba:ocultar', usuario={'id': 7}))
        assert 'autorizado' in e.telegram.respuestas[-1][1]
        assert e.instagram.acciones == []
    finally:
        await _cerrar(e)
