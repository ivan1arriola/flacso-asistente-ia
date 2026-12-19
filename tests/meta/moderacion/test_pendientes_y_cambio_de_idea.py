"""Volver a ver los comentarios pendientes y ocultar uno que se había dejado pasar."""

import pytest

from asistente.interfaces.meta.moderacion import texto_no_autorizado
from asistente.interfaces.meta.telegram import DespachadorTelegram
from dobles_comentarios import _comentario
from dobles_moderacion import SOSPECHOSO, TEXTO_HOSTIL, Clasificador, _armar, _cerrar, _correr, _pulsacion


@pytest.fixture
async def armar(tmp_path):
    armados = []

    async def armar(ids=("c1",), **kw):
        e = await _armar(tmp_path, Clasificador(SOSPECHOSO), **kw)
        armados.append(e)
        for i in ids:
            await e.comentarios.guardar([_comentario(i, TEXTO_HOSTIL)])
            await _correr(e.consumidor)
        return e

    yield armar
    for e in armados:
        await _cerrar(e)


async def tocar(e, dato, **kw):
    await e.decisiones.desde_telegram(_pulsacion(dato, **kw))
    return e.telegram.respuestas[-1][1]


def datos(botones):
    return [d for fila in botones or [] for _, d in fila]


async def test_recorre_los_pendientes_del_mas_viejo_al_mas_nuevo_y_cierra_el_aviso_anterior(armar):
    e = await armar(("c1", "c2"))
    assert await e.decisiones.contar_pendientes() == 2
    assert await tocar(e, "m:n:0") == ""
    assert datos(e.telegram.mensajes[-1][1]) == ["m:h:c1", "m:e:c1", "m:f:c1", "m:n:c1"]
    assert e.telegram.ediciones[-1][0] == 1001 and e.telegram.ediciones[-1][2] is None
    assert (await e.avisos.obtener("c1"))["mensaje_id"] == 1003
    assert await tocar(e, "m:n:c1") == ""
    assert "m:h:c2" in datos(e.telegram.mensajes[-1][1]) and "m:n:c2" not in datos(e.telegram.mensajes[-1][1])
    assert await tocar(e, "m:n:c2") == "No quedan más comentarios pendientes."


async def test_al_decidir_se_ofrece_el_siguiente_y_cancelar_lo_conserva(armar):
    e = await armar(("c1", "c2"))
    await tocar(e, "m:e:c1")
    await tocar(e, "m:x:c1")
    assert "m:n:c1" in datos(e.telegram.ediciones[-1][2])
    await tocar(e, "m:h:c1")
    assert datos(e.telegram.ediciones[-1][2]) == ["m:m:c1", "m:n:c1"]
    assert await tocar(e, "m:n:c1") == "" and "m:h:c2" in datos(e.telegram.mensajes[-1][1])


async def test_si_telegram_falla_al_reenviar_el_comentario_sigue_pendiente_con_su_aviso(armar):
    e = await armar()
    e.telegram.falla_envio = True
    assert "Telegram no aceptó" in await tocar(e, "m:n:0")
    fila = await e.avisos.obtener("c1")
    assert (fila["estado"], fila["mensaje_id"]) == ("pendiente", 1001) and e.telegram.ediciones == []


async def test_si_no_se_puede_cerrar_el_aviso_anterior_el_nuevo_sirve_igual(armar, caplog):
    e = await armar()
    e.telegram.falla_edicion = True
    assert await tocar(e, "m:n:0") == "" and "No se pudo cerrar" in caplog.text
    await tocar(e, "m:h:c1")
    assert (await e.avisos.obtener("c1"))["estado"] == "oculto"


async def test_un_aviso_que_nunca_salio_se_manda_al_recorrer(armar):
    e = await armar(())
    e.telegram.falla_envio = True
    await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
    await _correr(e.consumidor)
    assert "Telegram no aceptó" in await tocar(e, "m:n:0")
    e.telegram.falla_envio = False
    assert await tocar(e, "m:n:0") == "" and (await e.avisos.obtener("c1"))["estado"] == "pendiente"


async def test_ocultar_una_falsa_alarma(armar):
    e = await armar()
    await tocar(e, "m:f:c1")
    assert datos(e.telegram.ediciones[-1][2]) == ["m:hi:c1"]
    assert await tocar(e, "m:h:c1") != "Comentario oculto." and e.instagram.acciones == []  # un botón viejo no alcanza
    assert await tocar(e, "m:hi:c1") == "Comentario oculto."
    assert e.instagram.acciones == [("ocultar", "c1")] and (await e.avisos.obtener("c1"))["estado"] == "oculto"
    assert await e.comentarios.estado("c1") == "moderation"
    await tocar(e, "m:m:c1")
    assert datos(e.telegram.ediciones[-1][2]) == ["m:hi:c1"]  # mostrado: también se puede volver a ocultar


async def test_ocultar_igual_un_pendiente_se_rechaza(armar):
    e = await armar()
    assert "no está para volver a ocultar" in await tocar(e, "m:hi:c1") and e.instagram.acciones == []


async def test_si_instagram_no_oculta_la_falsa_alarma_queda_como_estaba(armar):
    e = await armar()
    await tocar(e, "m:f:c1")
    e.instagram._resultado = "rechazada"
    assert (await tocar(e, "m:hi:c1")).endswith("Sigue visible.")
    fila = await e.avisos.obtener("c1")
    assert (fila["estado"], fila["decidido_por"]) == ("falsa_alarma", "telegram:42")
    assert await e.comentarios.estado("c1") == "pending"  # sigue esperando su respuesta
    e.instagram._resultado = "incierta"
    assert "Puede haberse ocultado" in await tocar(e, "m:hi:c1")


@pytest.mark.parametrize("momento", ["armando", "preparado"])
async def test_ocultar_igual_frena_la_respuesta_que_estaba_en_camino(armar, momento):
    e = await armar()
    await tocar(e, "m:f:c1")
    assert (await e.comentarios.reclamar()).comentario_id == "c1"
    if momento == "preparado":
        await e.comentarios.preparar("c1", "privado", "publico")
    await tocar(e, "m:hi:c1")
    sesiones = []

    async def guardar_sesion(_):
        sesiones.append(1)

    await e.comentarios.preparar("c1", "privado", "publico", guardar_sesion=guardar_sesion)
    assert await e.comentarios.reservar("c1", "privado") is False and sesiones == []
    await _correr(e.consumidor)
    assert await e.comentarios.estado("c1") == "moderation" and e.instagram.acciones == [("ocultar", "c1")]


async def test_si_no_se_oculta_lo_que_estaba_preparado_se_envia_igual(armar):
    e = await armar()
    await tocar(e, "m:f:c1")
    await e.comentarios.reclamar()
    await e.comentarios.preparar("c1", "privado", "publico")
    e.instagram._resultado = "rechazada"
    await tocar(e, "m:hi:c1")
    assert await e.comentarios.estado("c1") == "prepared"


async def test_ocultar_y_mostrar_uno_ya_respondido_no_olvida_que_se_atendio(armar):
    e = await armar()
    await tocar(e, "m:f:c1")
    await e.comentarios.reclamar()
    await e.comentarios.preparar("c1", "privado", "publico")
    await _correr(e.consumidor)
    assert await e.comentarios.estado("c1") == "done"
    await tocar(e, "m:hi:c1")
    await tocar(e, "m:m:c1")
    assert await e.comentarios.estado("c1") == "done"


async def test_una_falsa_alarma_sobre_uno_ya_respondido_no_lo_contesta_otra_vez(armar):
    e = await armar()
    await e.comentarios.marcar("c1", "done", "")
    await tocar(e, "m:f:c1")
    assert await e.comentarios.estado("c1") == "done"


@pytest.mark.parametrize("dato", ["m:n:0", "m:hi:c1"])
async def test_los_botones_nuevos_exigen_autorizacion(armar, dato):
    e = await armar()
    assert await tocar(e, dato, usuario={"id": 7}) == texto_no_autorizado("7")
    assert e.telegram.alertas[-1] is True and len(e.telegram.mensajes) == 1 and e.instagram.acciones == []


async def test_el_comando_pendientes_cuenta_los_comentarios(armar):
    e = await armar()
    d = DespachadorTelegram(e.telegram, frozenset({"42"}), e.decisiones, None)
    await d.desde_telegram({"message": {"text": "/pendientes", "chat": {"id": int(e.telegram.chat_id)}, "from": {"id": 42}}})
    assert e.telegram.mensajes[-1][1] == [[("💬 Comentarios (1)", "m:n:0")]]
