"""Caminos de la moderación: Gemini que vence, aviso fallido y su reintento, decisiones con errores."""

import asyncio

import pytest
from types import SimpleNamespace

from asistente.application.moderacion import ClasificadorMixto
from asistente.domain.moderacion import Veredicto
from asistente.interfaces.meta.moderacion import DecisionesModeracion, Moderacion
from dobles_comentarios import _comentario
from dobles_moderacion import (
    SOSPECHOSO, TEXTO_HOSTIL, Clasificador, Instagram, TelegramFalso, _armar, _cerrar, _correr, _sospechoso,
)


class IACuelga:
    async def evaluar(self, texto):
        await asyncio.sleep(3600)


# --- Gemini con tope propio ---------------------------------------------------------------------------------


async def test_evaluar_cuando_gemini_vence_usa_el_veredicto_de_las_reglas():
    v = await ClasificadorMixto(IACuelga(), espera_ia=0.01).evaluar("pelotudo")  # reglas: media
    assert v.hostil and v.confianza == "media" and v.fuentes == ("reglas",)


async def test_revisar_cuando_gemini_cuelga_avisa_con_el_veredicto_de_reglas(tmp_path):
    e = await _armar(tmp_path, ClasificadorMixto(IACuelga(), espera_ia=0.01))
    try:
        await e.comentarios.guardar([_comentario("c1", "pelotudo")])
        await _correr(e.consumidor)
        [(texto, _)] = e.telegram.mensajes
        assert "Detectado por: reglas" in texto and "IA" not in texto
        assert e.instagram.enviados == [] and e.instagram.acciones == []
    finally:
        await _cerrar(e)


# --- Aviso fallido y reintento ------------------------------------------------------------------------------


async def _con_aviso_fallido(tmp_path, **kw):
    telegram = TelegramFalso(falla_envio=True)
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), telegram=telegram, **kw)
    await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
    await _correr(e.consumidor)
    return e


async def test_reintentar_aviso_cuando_telegram_responde_deja_el_aviso_pendiente_con_su_mensaje(tmp_path):
    e = await _con_aviso_fallido(tmp_path)
    try:
        e.telegram.falla_envio = False
        r = await e.decisiones.aplicar("c1", "reintentar_aviso", "panel:ana")
        assert (r.ok, r.mensaje) == (True, "Aviso reenviado por Telegram.")
        fila = await e.avisos.obtener("c1")
        assert (fila["estado"], fila["mensaje_id"]) == ("pendiente", 1001)
        assert [[d for _, d in f] for f in e.telegram.mensajes[0][1]] == [["m:h:c1", "m:e:c1"], ["m:f:c1"]]
        assert await e.comentarios.estado("c1") == "moderation"
    finally:
        await _cerrar(e)


async def test_reintentar_aviso_cuando_telegram_vuelve_a_fallar_sigue_aviso_fallido(tmp_path):
    e = await _con_aviso_fallido(tmp_path)
    try:
        r = await e.decisiones.aplicar("c1", "reintentar_aviso", "panel:ana")
        assert not r.ok and "http_400:400" in r.mensaje
        assert (await e.avisos.obtener("c1"))["estado"] == "aviso_fallido"
    finally:
        await _cerrar(e)


async def test_reintentar_aviso_cuando_el_aviso_ya_no_esta_fallido_no_hace_nada(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        r = await e.decisiones.aplicar("c1", "reintentar_aviso", "panel:ana")
        assert (r.ok, r.mensaje) == (False, "Ese aviso ya no está pendiente de reenvío.")
        assert len(e.telegram.mensajes) == 1
    finally:
        await _cerrar(e)


async def test_reintentar_aviso_sin_telegram_lo_explica(tmp_path):
    e = await _con_aviso_fallido(tmp_path)
    try:
        sin_telegram = DecisionesModeracion(e.avisos, e.comentarios, e.instagram, None)
        r = await sin_telegram.aplicar("c1", "reintentar_aviso", "panel:ana")
        assert (r.ok, r.mensaje) == (False, "Telegram no está configurado.")
    finally:
        await _cerrar(e)


async def test_ocultar_cuando_el_aviso_esta_fallido_oculta_sin_haber_avisado(tmp_path):
    e = await _con_aviso_fallido(tmp_path)
    try:
        r = await e.decisiones.aplicar("c1", "ocultar", "panel:ana")
        assert r.ok and e.instagram.acciones == [("ocultar", "c1")]
        assert (await e.avisos.obtener("c1"))["estado"] == "oculto"
        assert e.telegram.ediciones == []  # sin mensaje de Telegram no hay nada que editar
    finally:
        await _cerrar(e)


async def test_ocultar_cuando_el_aviso_esta_fallido_e_instagram_rechaza_sigue_fallido(tmp_path):
    e = await _con_aviso_fallido(tmp_path, instagram=Instagram("rechazada"))
    try:
        r = await e.decisiones.aplicar("c1", "ocultar", "panel:ana")
        assert not r.ok and "Sigue pendiente" in r.mensaje
        assert (await e.avisos.obtener("c1"))["estado"] == "aviso_fallido"
    finally:
        await _cerrar(e)


async def test_revisar_cuando_el_aviso_se_creo_a_la_vez_deja_el_comentario_a_la_espera():
    class Avisos:
        async def obtener(self, comentario_id):
            return None

        async def crear(self, *args):
            return False  # otro proceso lo creó entre la lectura y la escritura

    moderacion = Moderacion(Clasificador(SOSPECHOSO), TelegramFalso(), Avisos())
    comentario = SimpleNamespace(comentario_id="c1", publicacion_id="P1", texto=TEXTO_HOSTIL, channel="instagram")
    assert await moderacion.revisar(comentario, None, Instagram()) is True


async def test_revisar_cuando_ya_hay_un_aviso_pendiente_no_reevalua_y_lo_deja_a_la_espera(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        comentario = _comentario("c1", TEXTO_HOSTIL)
        assert await e.consumidor.moderacion.revisar(comentario, e.comentarios, e.instagram) is True
        assert len(e.telegram.mensajes) == 1
    finally:
        await _cerrar(e)


# --- Errores al decidir -------------------------------------------------------------------------------------


class InstagramQueLanza(Instagram):
    async def ocultar_comentario(self, comentario_id, ocultar=True):
        raise RuntimeError("red caída")


async def test_ocultar_cuando_instagram_lanza_una_excepcion_queda_pendiente(tmp_path):
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), instagram=InstagramQueLanza())
    try:
        await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
        await _correr(e.consumidor)
        r = await e.decisiones.aplicar("c1", "ocultar", "ana")
        assert not r.ok and "error_local" in r.mensaje
        assert (await e.avisos.obtener("c1"))["estado"] == "pendiente"
    finally:
        await _cerrar(e)


async def test_mostrar_cuando_instagram_lanza_una_excepcion_lo_explica(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.aplicar("c1", "ocultar", "ana")
        e.instagram.ocultar_comentario = InstagramQueLanza().ocultar_comentario
        r = await e.decisiones.aplicar("c1", "mostrar", "ana")
        assert (r.ok, r.mensaje) == (False, "No se pudo consultar a Instagram.")
        assert (await e.avisos.obtener("c1"))["estado"] == "oculto"
    finally:
        await _cerrar(e)


async def test_mostrar_cuando_instagram_rechaza_sigue_oculto(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.aplicar("c1", "ocultar", "ana")
        e.instagram._resultado = "rechazada"
        r = await e.decisiones.aplicar("c1", "mostrar", "ana")
        assert not r.ok and "http_400:100" in r.mensaje
        assert (await e.avisos.obtener("c1"))["estado"] == "oculto"
    finally:
        await _cerrar(e)


async def test_decidir_cuando_telegram_no_edita_el_mensaje_igual_se_registra_la_decision(tmp_path):
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), telegram=TelegramFalso(falla_edicion=True))
    try:
        await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
        await _correr(e.consumidor)
        assert (await e.decisiones.aplicar("c1", "falsa_alarma", "ana")).ok
        assert (await e.avisos.obtener("c1"))["estado"] == "falsa_alarma"
    finally:
        await _cerrar(e)


async def test_decidir_sin_telegram_registra_la_decision_sin_editar_nada(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        sin_telegram = DecisionesModeracion(e.avisos, e.comentarios, e.instagram, None)
        assert (await sin_telegram.aplicar("c1", "falsa_alarma", "ana")).ok
        assert e.telegram.ediciones == []
        assert sin_telegram.secreto == ""
    finally:
        await _cerrar(e)


async def test_decidir_sobre_un_comentario_sin_aviso_lo_explica(tmp_path):
    e = await _armar(tmp_path, Clasificador(None))
    try:
        r = await e.decisiones.aplicar("no-existe", "ocultar", "ana")
        assert (r.ok, r.mensaje) == (False, "No hay un aviso de moderación para ese comentario.")
    finally:
        await _cerrar(e)


# --- Webhook de Telegram ------------------------------------------------------------------------------------


async def test_registrar_webhook_cuando_telegram_acepta_devuelve_ok(tmp_path):
    telegram = TelegramFalso()
    assert await DecisionesModeracion(None, None, None, telegram).registrar_webhook("https://x/telegram/webhook") == (True, "")


async def test_registrar_webhook_cuando_telegram_rechaza_devuelve_el_motivo():
    telegram = TelegramFalso(webhook=(False, "http_401:401"))
    assert await DecisionesModeracion(None, None, None, telegram).registrar_webhook("https://x") == (False, "http_401:401")


async def test_registrar_webhook_sin_telegram_devuelve_falso_con_motivo():
    assert await DecisionesModeracion(None, None, None, None).registrar_webhook("https://x") == (False, "sin_telegram")


# --- Aviso ---------------------------------------------------------------------------------------------------


async def test_armar_aviso_cuando_el_detalle_falla_usa_la_publicacion_y_omite_el_usuario(tmp_path):
    class SinDetalle(Instagram):
        async def detalle_comentario(self, comentario_id, publicacion_id):
            raise RuntimeError("Graph caído")

    e = await _armar(tmp_path, Clasificador(Veredicto(True, "insulto", "alta")), instagram=SinDetalle())
    try:
        await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
        await _correr(e.consumidor)
        [(texto, _)] = e.telegram.mensajes
        assert "Publicación: P1" in texto and "Usuario:" not in texto
        assert "Detectado por" not in texto and "Detalle:" not in texto
    finally:
        await _cerrar(e)


async def test_desde_telegram_sin_telegram_configurado_ignora_la_pulsacion():
    sin_telegram = DecisionesModeracion(None, None, None, None)
    assert await sin_telegram.desde_telegram({"callback_query": {"id": "1"}}) is None


async def test_evaluar_cuando_el_modelo_llama_a_otra_funcion_es_un_error():
    from asistente.application.llm import LLMReply, ToolCall
    from asistente.application.moderacion import ClasificadorModeracion

    class LLM:
        async def generate(self, *args, **kwargs):
            return LLMReply(tool_calls=(ToolCall("otra_cosa", {}),))

    with pytest.raises(ValueError):
        await ClasificadorModeracion(LLM()).evaluar("un comentario cualquiera con varias palabras")


def test_el_almacen_de_avisos_sin_base_sql_no_se_puede_crear():
    from asistente.infrastructure.meta.moderacion import ModeracionStore

    with pytest.raises(ValueError):
        ModeracionStore("")


async def test_crear_un_aviso_que_ya_existe_devuelve_falso(tmp_path):
    from asistente.infrastructure.meta.moderacion import ModeracionStore

    store = ModeracionStore(f"sqlite+aiosqlite:///{tmp_path / 'a.db'}")
    try:
        assert await store.crear("c1", "P1", "texto", "insulto", "", "aviso") is True
        assert await store.crear("c1", "P1", "texto", "insulto", "", "aviso") is False
    finally:
        await store.close()


async def test_recuperar_interrumpidos_cuando_quedo_procesando_vuelve_a_poder_decidirse(tmp_path):
    from asistente.infrastructure.meta.moderacion import ModeracionStore

    store = ModeracionStore(f"sqlite+aiosqlite:///{tmp_path / 'a.db'}")
    try:
        await store.crear("sin_aviso", "P1", "t", "insulto", "", "aviso")
        await store.crear("con_aviso", "P1", "t", "insulto", "", "aviso")
        await store.fijar_mensaje("con_aviso", 7)
        await store.crear("decidido", "P1", "t", "insulto", "", "aviso")
        for c in ("sin_aviso", "con_aviso"):
            await store.transicion(c, "pendiente", "procesando")
        await store.transicion("decidido", "pendiente", "oculto", "ana")

        assert await store.recuperar_interrumpidos() == 2
        assert (await store.obtener("sin_aviso"))["estado"] == "aviso_fallido"
        assert (await store.obtener("con_aviso"))["estado"] == "pendiente"
        assert (await store.obtener("decidido"))["estado"] == "oculto"
    finally:
        await store.close()


async def test_recuperar_interrumpidos_cuando_el_proceso_murio_antes_de_avisar_deja_aviso_fallido(tmp_path):
    from asistente.infrastructure.meta.moderacion import ModeracionStore

    store = ModeracionStore(f"sqlite+aiosqlite:///{tmp_path / 'z.db'}")
    try:
        await store.crear("zombi", "P1", "t", "insulto", "", "aviso")  # pendiente, sin mensaje de Telegram
        await store.crear("visto", "P1", "t", "insulto", "", "aviso")
        await store.fijar_mensaje("visto", 9)

        assert await store.recuperar_interrumpidos() == 1
        assert (await store.obtener("zombi"))["estado"] == "aviso_fallido"
        assert (await store.obtener("visto"))["estado"] == "pendiente"
    finally:
        await store.close()


async def test_reintentar_aviso_en_ensayo_cuando_telegram_responde_reenvia_sin_eliminar(tmp_path):
    e = await _con_aviso_fallido(tmp_path, permite_eliminar=False)
    try:
        e.telegram.falla_envio = False
        r = await e.decisiones.aplicar("c1", "reintentar_aviso", "panel:ana")
        assert r.ok and [[d for _, d in f] for f in e.telegram.mensajes[0][1]] == [["m:h:c1"], ["m:f:c1"]]
    finally:
        await _cerrar(e)
