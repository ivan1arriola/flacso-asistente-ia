"""Flujo completo: detectar, avisar por Telegram y decidir (botones o panel)."""

import asyncio

import pytest

from asistente.domain.moderacion import Veredicto
from dobles_comentarios import _comentario
from dobles_moderacion import SOSPECHOSO, TEXTO_HOSTIL, Clasificador, Instagram, TelegramFalso, _armar, _cerrar, _correr, _pulsacion, _sospechoso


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


async def test_revisar_cuando_telegram_falla_deja_aviso_fallido_y_no_sigue_el_flujo_normal(tmp_path):
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), telegram=TelegramFalso(falla_envio=True))
    try:
        await e.comentarios.guardar([_comentario("c1", "Género")])
        await _correr(e.consumidor)
        assert (await e.avisos.obtener("c1"))["estado"] == "aviso_fallido"
        assert await e.comentarios.estado("c1") == "moderation"
        assert e.instagram.enviados == [] and e.instagram.acciones == []  # nada se responde ni se oculta solo
        await e.comentarios.recuperar_interrumpidos()  # un reinicio no lo manda a revisión
        assert await e.comentarios.estado("c1") == "moderation"
    finally:
        await _cerrar(e)


async def test_revisar_cuando_los_envios_estan_apagados_avisa_igual_y_no_responde(tmp_path):
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), enviar=False)
    try:
        await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
        await _correr(e.consumidor)
        assert len(e.telegram.mensajes) == 1 and (await e.avisos.obtener("c1"))["estado"] == "pendiente"
        assert e.instagram.enviados == [] and e.instagram.acciones == []
    finally:
        await _cerrar(e)


async def test_revisar_cuando_los_envios_estan_apagados_y_no_es_sospechoso_no_avisa(tmp_path):
    e = await _armar(tmp_path, Clasificador(None), enviar=False)
    try:
        await e.comentarios.guardar([_comentario("c1", "Género")])
        await _correr(e.consumidor)
        assert e.telegram.mensajes == [] and e.instagram.enviados == []
        assert await e.comentarios.estado("c1") == "simulated"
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


async def test_el_boton_ocultar_oculta_y_responde_a_quien_pulso(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:h:c1"))
        assert e.instagram.acciones == [("ocultar", "c1")]
        assert e.telegram.respuestas == [("cb1", "Comentario oculto.")]
        assert "Ocultado por telegram:42" in e.telegram.ediciones[-1][1]
        assert (await e.avisos.obtener("c1"))["decidido_por"] == "telegram:42"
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


async def test_sin_usuarios_autorizados_llega_el_aviso_pero_no_se_puede_decidir_por_telegram(tmp_path):
    e = await _sospechoso(tmp_path, autorizados=frozenset())
    try:
        assert len(e.telegram.mensajes) == 1
        await e.decisiones.desde_telegram(_pulsacion("m:h:c1"))
        assert e.instagram.acciones == [] and "autorizado" in e.telegram.respuestas[-1][1]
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


def _despachador(e, autorizados=frozenset()):
    from asistente.interfaces.meta.telegram import DespachadorTelegram

    return DespachadorTelegram(e.telegram, autorizados, e.decisiones)


async def test_prueba_botones_confirma_pulsacion_sin_tocar_instagram(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await _despachador(e).desde_telegram(_pulsacion('prueba:ocultar'))
        assert e.telegram.respuestas == [('cb1', 'Botón de prueba recibido correctamente.')]
        assert e.instagram.acciones == []
        assert (await e.avisos.obtener('c1'))['estado'] == 'pendiente'
    finally:
        await _cerrar(e)


async def test_prueba_botones_respeta_chat_y_usuarios_autorizados(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        d = _despachador(e, frozenset({'42'}))
        await d.desde_telegram(_pulsacion('prueba:ocultar', chat='-999'))
        assert e.telegram.respuestas == []
        await d.desde_telegram(_pulsacion('prueba:ocultar', usuario={'id': 7}))
        assert 'autorizado' in e.telegram.respuestas[-1][1]
        assert e.instagram.acciones == []
    finally:
        await _cerrar(e)


async def test_ensayo_cuando_llega_un_aviso_no_trae_el_boton_eliminar(tmp_path):
    e = await _sospechoso(tmp_path, permite_eliminar=False)
    try:
        [(_, botones)] = e.telegram.mensajes
        assert [[d for _, d in fila] for fila in botones] == [["m:h:c1"], ["m:f:c1"]]
    finally:
        await _cerrar(e)


async def test_ensayo_cuando_se_pulsa_un_eliminar_viejo_se_rechaza_sin_llamar_a_graph(tmp_path):
    e = await _sospechoso(tmp_path, permite_eliminar=False)
    try:
        for dato in ("m:e:c1", "m:ec:c1"):
            await e.decisiones.desde_telegram(_pulsacion(dato))
        assert e.instagram.acciones == [] and (await e.avisos.obtener("c1"))["estado"] == "pendiente"
        assert e.telegram.respuestas[-2:] == [("cb1", "En modo ensayo no se elimina en Instagram.")] * 2
    finally:
        await _cerrar(e)


async def test_ensayo_cuando_se_oculta_o_se_cancela_el_aviso_se_ejecuta_sin_eliminar(tmp_path):
    e = await _sospechoso(tmp_path, permite_eliminar=False)
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:x:c1"))
        assert [d for fila in e.telegram.ediciones[-1][2] for _, d in fila] == ["m:h:c1", "m:f:c1"]
        await e.decisiones.desde_telegram(_pulsacion("m:h:c1"))
        assert e.instagram.acciones == [("ocultar", "c1")] and (await e.avisos.obtener("c1"))["estado"] == "oculto"
    finally:
        await _cerrar(e)


async def test_envios_activos_cuando_se_confirma_eliminar_se_elimina(tmp_path):
    e = await _sospechoso(tmp_path)
    try:
        await e.decisiones.desde_telegram(_pulsacion("m:e:c1"))
        await e.decisiones.desde_telegram(_pulsacion("m:ec:c1"))
        assert e.instagram.acciones == [("eliminar", "c1")] and (await e.avisos.obtener("c1"))["estado"] == "eliminado"
    finally:
        await _cerrar(e)
