"""Elegir el vínculo a mano, corregirlo, recorrer lo pendiente y los comandos de consulta."""

from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest

from asistente.application.salud_ia import EstadoIA
from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.models import MetaCuenta, PublicacionMeta
from asistente.infrastructure.telegram.client import TelegramClient
from asistente.interfaces.meta.estado import resumen_estado
from asistente.interfaces.meta.moderacion import texto_no_autorizado
from asistente.interfaces.meta.publicaciones import REEMPLAZADO, SIN_AVISO, SIN_ELEGIR
from asistente.interfaces.meta.telegram import AYUDA, COMANDOS, DespachadorTelegram
from dobles_publicaciones import (
    AHORA, CHARLA, CHAT, MAESTRIA, SEMINARIO, TOKEN, CatalogoCaido, EventosCaidos, InstagramFalso, armar_servicio, cerrar, publicacion,
)
from helpers import RepoEventos, RepoProgramas, resumen

ID_LARGO = "9" * 34


@pytest.fixture
async def armar(tmp_path):
    armados = []

    async def armar(publicaciones=((111, "Un saludo"),), avisar=True, **kw):
        e = armar_servicio(tmp_path, instagram=InstagramFalso([publicacion(i, t) for i, t in publicaciones]), **kw)
        armados.append(e)
        e.despachador = DespachadorTelegram(e.telegram, frozenset({"42"}), None, e.servicio)
        if avisar:
            await e.servicio.buscar_nuevas()
        return e

    yield armar
    for e in armados:
        await cerrar(e)


async def tocar(e, dato, mensaje=1001, usuario=42):
    await e.despachador.desde_telegram({"callback_query": {
        "id": "cb", "from": {"id": usuario}, "data": dato, "message": {"message_id": mensaje, "chat": {"id": int(CHAT)}}}})
    return e.telegram.respuestas[-1][1]


async def escribir(e, texto, responde_a=None, usuario=42):
    mensaje = {"text": texto, "chat": {"id": int(CHAT)}, "from": {"id": usuario}}
    if responde_a:
        mensaje["reply_to_message"] = {"message_id": responde_a}
    await e.despachador.desde_telegram({"message": mensaje})


def datos(botones):
    return [d for fila in botones or [] for _, d in fila]


def rotulos(botones):
    return [t for fila in botones or [] for t, _ in fila]


# --- Sugerencia sobre el texto completo --------------------------------------------------------------


async def test_el_nombre_despues_del_caracter_300_tambien_se_sugiere(armar):
    largo = f"{'palabra ' * 45}{MAESTRIA}"
    e = await armar([(111, largo)], avisar=False)
    e.instagram.por_id["111"] = PublicacionMeta("111", largo, "https://www.instagram.com/p/COD111/", "", "")
    await e.servicio.buscar_nuevas()
    assert (await e.store.obtener("111"))["sugerido_programas"] == [1]
    assert f"Sugerido: {MAESTRIA}" in e.telegram.mensajes[0][0]


async def test_si_meta_no_devuelve_el_texto_completo_se_avisa_con_lo_guardado(armar):
    e = await armar([(111, f"{'palabra ' * 45}{MAESTRIA}")])
    assert len(e.telegram.mensajes) == 1 and (await e.store.obtener("111"))["estado"] == "preguntada"


# --- Elegir ------------------------------------------------------------------------------------------


async def test_elegir_un_posgrado_y_un_evento_y_confirmar_los_dos(armar):
    e = await armar()
    await tocar(e, "p:e:111:1")
    assert datos(e.telegram.ediciones[-1][2]) == ["p:l:111:1:o0", "p:l:111:1:s0", "p:l:111:1:e0", "p:b:111:1"]
    await tocar(e, "p:l:111:1:o0")
    assert MAESTRIA in rotulos(e.telegram.ediciones[-1][2]) and SEMINARIO not in rotulos(e.telegram.ediciones[-1][2])
    await tocar(e, "p:v:111:1:o1")
    await tocar(e, "p:v:111:1:e50")
    _, texto, botones = e.telegram.ediciones[-1]
    assert f"Sugerido: {MAESTRIA} · {CHARLA} (evento)" in texto and "p:c:111:1" in datos(botones)
    assert (await e.store.obtener("111"))["programas"] == []  # todavía no se confirmó
    assert await tocar(e, "p:c:111:1") == "Vinculada."
    fila = await e.store.obtener("111")
    assert (fila["programas"], fila["eventos"], fila["estado"]) == ([1], [50], "etiquetada")


async def test_lo_marcado_se_ve_en_la_lista_y_tocarlo_otra_vez_lo_quita(armar):
    e = await armar()
    await tocar(e, "p:v:111:1:s3")
    await tocar(e, "p:l:111:1:s0")
    assert f"✓ {SEMINARIO}" in rotulos(e.telegram.ediciones[-1][2])
    await tocar(e, "p:v:111:1:s3")
    assert (await e.store.obtener("111"))["sugerido_seminarios"] == []
    assert "p:c:111:1" not in datos(e.telegram.ediciones[-1][2])
    assert await tocar(e, "p:c:111:1") == SIN_ELEGIR  # un botón viejo no confirma un vínculo vacío
    assert (await e.store.obtener("111"))["estado"] == "preguntada"


async def test_la_lista_se_pagina_y_una_pagina_de_mas_muestra_la_ultima(armar):
    e = await armar(programas=RepoProgramas([resumen(i, f"Maestría {i:02}", "maestria") for i in range(1, 20)]))
    await tocar(e, "p:l:111:1:o0")
    assert "(1 de 3)" in e.telegram.ediciones[-1][1] and datos(e.telegram.ediciones[-1][2])[-2:] == ["p:l:111:1:o1", "p:b:111:1"]
    await tocar(e, "p:l:111:1:o1")
    assert datos(e.telegram.ediciones[-1][2])[-3:-1] == ["p:l:111:1:o0", "p:l:111:1:o2"]
    await tocar(e, "p:l:111:1:o9")
    assert rotulos(e.telegram.ediciones[-1][2]) == ["Maestría 17", "Maestría 18", "Maestría 19", "◀️ Anteriores", "↩️ Volver"]


async def test_volver_muestra_el_aviso_con_sus_botones(armar):
    e = await armar()
    await tocar(e, "p:b:111:1")
    assert datos(e.telegram.ediciones[-1][2]) == ["p:e:111:1", "p:n:111:1"]


async def test_una_lista_vacia_lo_dice_y_no_toca_el_mensaje(armar):
    e = await armar(eventos=RepoEventos([]))
    assert await tocar(e, "p:l:111:1:e0") == "No hay eventos próximos para elegir."
    assert e.telegram.ediciones == []


async def test_con_el_sitio_caido_elegir_lo_dice_y_no_cambia_nada(armar):
    e = await armar(programas=CatalogoCaido(), eventos=EventosCaidos())
    assert "no respondió" in await tocar(e, "p:l:111:1:o0")
    assert "no respondió" in await tocar(e, "p:v:111:1:o1")
    await escribir(e, "maestría", responde_a=1001)
    assert "no respondió" in e.telegram.textos[-1] and (await e.store.obtener("111"))["sugerido_programas"] == []


async def test_una_opcion_que_no_existe_no_se_marca(armar):
    e = await armar()
    assert await tocar(e, "p:v:111:1:o999") == "Esa opción ya no está disponible."
    assert (await e.store.obtener("111"))["sugerido_programas"] == []


async def test_si_no_se_sabe_que_muestra_el_mensaje_no_se_puede_confirmar_nada(armar):
    e = await armar([(111, MAESTRIA)])
    e.telegram.falla_edicion = True
    assert "No pude actualizar" in await tocar(e, "p:v:111:1:o2")
    assert await tocar(e, "p:c:111:1") == SIN_ELEGIR
    assert (await e.store.obtener("111"))["estado"] == "preguntada"


async def test_un_vinculo_que_ya_no_esta_en_el_sitio_se_puede_quitar(armar):
    e = await armar([(111, CHARLA)])
    e.servicio.eventos = RepoEventos([])
    await tocar(e, "p:l:111:1:e0")
    assert datos(e.telegram.ediciones[-1][2]) == ["p:v:111:1:e50", "p:b:111:1"]
    assert "ya no está en el sitio" in rotulos(e.telegram.ediciones[-1][2])[0]
    await tocar(e, "p:v:111:1:e50")
    assert (await e.store.obtener("111"))["sugerido_eventos"] == []


async def test_un_boton_de_un_aviso_anterior_no_cambia_nada(armar):
    e = await armar()
    assert await tocar(e, "p:v:111:7:o1") == REEMPLAZADO
    assert await tocar(e, "p:v:222:1:o1") == "Esa publicación ya está resuelta."
    assert e.telegram.ediciones == []


async def test_si_el_aviso_cambia_mientras_se_marca_no_se_guarda(armar):
    e = await armar()

    async def no(*_):
        return False

    e.store.marcar = no
    assert await tocar(e, "p:v:111:1:o1") == REEMPLAZADO


@pytest.mark.parametrize("dato", ["p:v:111:1", "p:e:111:1:o1", "p:v:111:1:x1", "p:l:111", "p:s:abc"])
async def test_un_dato_mal_formado_solo_apaga_el_cargando(armar, dato):
    e = await armar()
    assert await tocar(e, dato) == "" and e.telegram.ediciones == []


async def test_ningun_boton_pasa_los_64_bytes_con_los_ids_mas_largos(armar):
    programas = RepoProgramas([resumen(99_999_990 + i, f"Maestría con un nombre muy largo {'x' * 60}", "maestria") for i in range(9)])
    e = await armar([(ID_LARGO, "Un saludo"), (222, "Otro")], programas=programas)
    largo = next(i for i, (_, b) in enumerate(e.telegram.mensajes) if ID_LARGO in datos(b)[0])
    for dato in ("e", "b"):
        await tocar(e, f"p:{dato}:{ID_LARGO}:1", mensaje=1001 + largo)
    await tocar(e, f"p:l:{ID_LARGO}:1:o0", mensaje=1001 + largo)
    botones = [b for _, b in e.telegram.mensajes] + [b for *_, b in e.telegram.ediciones]
    assert max(len(d.encode()) for b in botones for d in datos(b)) <= 64
    assert max(len(t) for t in rotulos(e.telegram.ediciones[-1][2])) <= 62


# --- Buscar respondiendo al aviso --------------------------------------------------------------------


async def test_responder_al_aviso_muestra_coincidencias_y_se_puede_confirmar(armar):
    e = await armar()
    await escribir(e, "inclusión educativa", responde_a=1001)
    texto, botones = e.telegram.mensajes[-1]
    assert "Coincidencias con «inclusión educativa»" in texto and datos(botones)[0] == "p:v:111:1:s3"
    assert e.telegram.ediciones[-1][0] == 1001 and e.telegram.ediciones[-1][2] is None  # el anterior queda sin botones
    await tocar(e, "p:v:111:1:s3", mensaje=1002)
    await tocar(e, "p:c:111:1", mensaje=1002)
    assert (await e.store.obtener("111"))["seminarios"] == [3]


async def test_si_no_se_cierra_el_aviso_anterior_sus_botones_no_confirman_lo_marcado_en_el_nuevo(armar):
    e = await armar([(111, MAESTRIA)])
    e.telegram.falla_edicion = True
    await escribir(e, "inclusión educativa", responde_a=1001)
    e.telegram.falla_edicion = False
    await tocar(e, "p:v:111:1:s3", mensaje=1002)
    for dato in ("p:c:111:1", "p:n:111:1", "p:v:111:1:o2"):
        assert await tocar(e, dato, mensaje=1001) == REEMPLAZADO
    assert (await e.store.obtener("111"))["estado"] == "preguntada"
    assert await tocar(e, "p:c:111:1", mensaje=1002) == "Vinculada."


async def test_buscar_con_solo_los_eventos_caidos_encuentra_los_programas(armar):
    e = await armar(eventos=EventosCaidos())
    await escribir(e, "inclusión educativa", responde_a=1001)
    assert datos(e.telegram.mensajes[-1][1])[0] == "p:v:111:1:s3"


async def test_responder_con_la_sigla_encuentra_el_programa(armar):
    e = await armar()
    await escribir(e, "MESYP", responde_a=1001)
    assert datos(e.telegram.mensajes[-1][1])[0] == "p:v:111:1:o1"


async def test_responder_sin_coincidencias_a_otro_mensaje_o_a_una_resuelta_lo_explica(armar):
    e = await armar()
    await escribir(e, "astronomía", responde_a=1001)
    assert "No encontré nada parecido" in e.telegram.textos[-1]
    await escribir(e, "género", responde_a=5)
    assert "/pendientes" in e.telegram.textos[-1]
    await tocar(e, "p:n:111:1")
    await escribir(e, "género", responde_a=1001)
    assert "ya está resuelta" in e.telegram.textos[-1] and len(e.telegram.mensajes) == 1


async def test_si_telegram_rechaza_los_resultados_el_aviso_anterior_sigue_sirviendo(armar):
    e = await armar()
    e.telegram.falla_envio = True
    await escribir(e, "género", responde_a=1001)
    assert "Telegram no aceptó" in e.telegram.textos[-1]
    assert (await e.store.obtener("111"))["mensaje_id"] == 1001 and e.telegram.ediciones == []


# --- Corregir ----------------------------------------------------------------------------------------


async def test_corregir_reabre_con_los_vinculos_actuales_e_invalida_los_botones_viejos(armar):
    e = await armar([(111, MAESTRIA)])
    await tocar(e, "p:c:111:1")
    assert "Reabierta" in await tocar(e, "p:r:111:1")
    fila = await e.store.obtener("111")
    assert (fila["estado"], fila["intento"], fila["sugerido_programas"]) == ("preguntada", 2, [1])
    assert (await e.servicio.vinculos("111")).programas == ()  # reabierta: no se usa
    assert await tocar(e, "p:n:111:1") == REEMPLAZADO
    await tocar(e, "p:v:111:2:o1")
    await tocar(e, "p:v:111:2:o2")
    await tocar(e, "p:c:111:2")
    assert (await e.store.obtener("111"))["programas"] == [2]
    assert "ya cambió" in await tocar(e, "p:r:111:1")


async def test_corregir_sin_poder_editar_el_mensaje_manda_a_pendientes(armar):
    e = await armar()
    await tocar(e, "p:n:111:1")
    e.telegram.falla_edicion = True
    assert "/pendientes" in await tocar(e, "p:r:111:1")


async def test_descartar_despues_de_corregir_olvida_los_vinculos(armar):
    e = await armar([(111, MAESTRIA)])
    for dato in ("p:c:111:1", "p:r:111:1", "p:n:111:2"):
        await tocar(e, dato)
    fila = await e.store.obtener("111")
    assert (fila["estado"], fila["programas"]) == ("sin_vinculo", [])


# --- Pendientes --------------------------------------------------------------------------------------


async def test_pendientes_cuenta_y_recorre_de_a_una_sin_repetir(armar):
    e = await armar([(111, "Uno"), (222, "Dos"), (333, "Tres")])
    await escribir(e, "/pendientes")
    assert e.telegram.mensajes[-1][1] == [[("📌 Publicaciones (3)", "p:s:0")]]
    vistas, dato = [], "p:s:0"
    while dato:
        assert await tocar(e, dato) == ""
        botones = datos(e.telegram.mensajes[-1][1])
        vistas.append(botones[0].split(":")[2])
        dato = next((d for d in botones if d.startswith("p:s:")), "")
    assert sorted(vistas) == ["111", "222", "333"]
    assert await tocar(e, f"p:s:{vistas[-1]}") == "No quedan más publicaciones pendientes."
    cerrados = [b for m, t, b in e.telegram.ediciones if REEMPLAZADO in t]
    assert cerrados == [None] * 3


async def test_reenviar_conserva_lo_que_ya_se_habia_marcado(armar):
    e = await armar()
    await tocar(e, "p:v:111:1:o2")
    await tocar(e, "p:s:0")
    assert "Sugerido: Diploma en Género" in e.telegram.mensajes[-1][0]
    assert await tocar(e, "p:c:111:2", mensaje=1002) == "Vinculada."


async def test_si_telegram_falla_al_reenviar_la_publicacion_sigue_pendiente(armar):
    e = await armar()
    e.telegram.falla_envio = True
    assert "/pendientes" in await tocar(e, "p:s:0")
    assert await e.store.contar_por_decidir() == 1
    for dato in ("p:n:111:1", "p:e:111:1"):  # el aviso que quedó a la vista no dice que está resuelta
        assert await tocar(e, dato) == SIN_AVISO
    await escribir(e, "género", responde_a=1001)
    assert e.telegram.textos[-1] == SIN_AVISO
    e.telegram.falla_envio = False
    assert await tocar(e, "p:s:0") == ""


async def test_al_decidir_se_ofrece_la_siguiente(armar):
    e = await armar([(111, "Uno"), (222, "Dos")])
    primera = datos(e.telegram.mensajes[0][1])[0].split(":")[2]
    await tocar(e, "p:s:0")
    siguiente = datos(e.telegram.mensajes[-1][1])[0].split(":")[2]
    await tocar(e, f"p:n:{siguiente}:2", mensaje=1003)
    assert f"p:r:{siguiente}:2" in datos(e.telegram.ediciones[-1][2]) and primera


async def test_sin_nada_pendiente_lo_dice(armar):
    e = await armar([])
    await escribir(e, "/pendientes")
    assert e.telegram.textos == ["No hay nada pendiente."]


# --- Permisos ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("dato", ["p:e:111:1", "p:l:111:1:o0", "p:v:111:1:o1", "p:b:111:1", "p:r:111:1", "p:s:0"])
async def test_ningun_boton_nuevo_responde_a_quien_no_esta_autorizado(armar, dato):
    e = await armar()
    antes = await e.store.obtener("111")
    assert await tocar(e, dato, usuario=7) == texto_no_autorizado("7") and e.telegram.alertas[-1] is True
    assert await e.store.obtener("111") == antes and e.telegram.ediciones == [] and len(e.telegram.mensajes) == 1


@pytest.mark.parametrize("texto", ["/pendientes", "/estado", "/ayuda", "/start"])
async def test_ningun_comando_nuevo_responde_a_quien_no_esta_autorizado(armar, texto):
    e = await armar()
    await escribir(e, texto, usuario=7)
    assert e.telegram.textos == [texto_no_autorizado("7")] and len(e.telegram.mensajes) == 1


async def test_responder_a_un_aviso_sin_autorizacion_no_busca(armar):
    e = await armar()
    await escribir(e, "género", responde_a=1001, usuario=7)
    assert e.telegram.textos == [texto_no_autorizado("7")] and len(e.telegram.mensajes) == 1


def test_el_aviso_de_no_autorizado_entra_en_la_ventana_de_telegram():
    assert len(texto_no_autorizado("9" * 20)) <= 190


# --- Ayuda, estado y menú ----------------------------------------------------------------------------


@pytest.mark.parametrize("texto", ["/ayuda", "/start", "/estado"])
async def test_ayuda_muestra_los_comandos(armar, texto):  # /estado sin servicio que consultar también ayuda
    e = await armar()
    await escribir(e, texto)
    assert e.telegram.textos == [AYUDA] and all(f"/{c}" in AYUDA for c in COMANDOS)


async def test_estado_manda_el_resumen(armar):
    e = await armar()

    async def estado():
        return "todo bien"

    e.despachador = DespachadorTelegram(e.telegram, frozenset({"42"}), None, e.servicio, estado)
    await escribir(e, "/estado")
    assert e.telegram.textos == ["todo bien"]


async def test_registrar_el_webhook_tambien_registra_el_menu_y_si_falla_no_importa(armar, caplog):
    e = await armar()
    await e.despachador.registrar_webhook("https://x")
    assert e.telegram.comandos == COMANDOS

    async def falla(_):
        return False, "http_400"

    e.telegram.registrar_comandos = falla
    assert await e.despachador.registrar_webhook("https://x") == (True, "")
    assert "menú de comandos" in caplog.text


async def test_el_cliente_registra_los_comandos_solo_en_su_chat_y_muestra_alertas():
    import json

    pedidos = []

    def manejador(request):
        pedidos.append((request.url.path.rsplit("/", 1)[1], json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "result": True})

    telegram = TelegramClient(TOKEN, CHAT, httpx.AsyncClient(transport=httpx.MockTransport(manejador)))
    assert await telegram.registrar_comandos({"estado": "Ver"}) == (True, "")
    await telegram.responder_pulsacion("cb", "no", alerta=True)
    assert pedidos[0] == ("setMyCommands", {"commands": [{"command": "estado", "description": "Ver"}],
                                            "scope": {"type": "chat", "chat_id": CHAT}})
    assert pedidos[1][1]["show_alert"] is True


async def test_editar_un_mensaje_que_ya_estaba_igual_no_es_un_error():
    def manejador(_):
        return httpx.Response(400, json={"ok": False, "error_code": 400,
                                         "description": "Bad Request: message is not modified: specified new message content"})

    telegram = TelegramClient(TOKEN, CHAT, httpx.AsyncClient(transport=httpx.MockTransport(manejador)))
    assert await telegram.editar(1, "igual") == (True, "")


@pytest.mark.parametrize("respuesta,esperado", [
    (httpx.Response(200, json={"id": "1"}), ""), (httpx.Response(401, json={}), "http_401"),
    (httpx.ReadTimeout("x"), "timeout"), (httpx.ConnectError("x"), "error_transporte"),
])
async def test_comprobar_una_cuenta_de_meta_devuelve_un_codigo_corto(respuesta, esperado):
    def manejador(request):
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    cliente = MetaClient(MetaCuenta("instagram", "1", "tok", "sec", "", "v26.0"),
                         httpx.AsyncClient(transport=httpx.MockTransport(manejador)))
    assert await cliente.comprobar() == esperado


def _runtime(ia=None, **cambios):
    def dar(valor):
        async def f():
            if isinstance(valor, Exception):
                raise valor
            return valor
        return f

    base = dict(
        aplicacion=SimpleNamespace(salud=SimpleNamespace(estado=lambda: ia) if ia else None),
        clientes={"instagram": SimpleNamespace(comprobar=dar("")), "messenger": SimpleNamespace(comprobar=dar("http_401"))},
        webhook_telegram_ok=True, webhook_telegram_motivo="", comentarios=SimpleNamespace(
            ultimo_recibido=dar(AHORA), rechazadas=lambda desde: dar({"messenger": 32})()),
        store=SimpleNamespace(recuentos=dar({"review": 2})), decisiones=SimpleNamespace(contar_pendientes=dar(6)),
        publicaciones=SimpleNamespace(store=SimpleNamespace(contar_por_decidir=dar(49)), ultimo_error="Instagram (timeout)"))
    return SimpleNamespace(**{**base, **cambios}), dar


async def test_el_estado_resume_todo_con_la_hora_de_montevideo():
    runtime, _ = _runtime(EstadoIA(True))
    texto = await resumen_estado(runtime, enviar=True, zona=ZoneInfo("America/Montevideo"))
    for parte in ("✅ Gemini responde", "✅ Instagram responde", "❌ Facebook: http_401. El token venció", "⚠️ Facebook rechazó 32 respuestas", "botones registrados",
                  "Respuestas reales activas", "Último comentario: 20/11 09:00", "Mensajes para revisar: 2",
                  "Comentarios por decidir: 6", "Publicaciones por vincular: 49", "⚠️ Publicaciones: Instagram (timeout)"):
        assert parte in texto


async def test_el_estado_responde_aunque_fallen_las_partes():
    runtime, dar = _runtime(EstadoIA(False, "cuota"), webhook_telegram_ok=False)
    roto = dar(RuntimeError("secreto"))
    runtime.clientes = {"instagram": SimpleNamespace(comprobar=roto)}
    runtime.comentarios.ultimo_recibido = runtime.store.recuentos = runtime.decisiones.contar_pendientes = roto
    runtime.publicaciones.store.contar_por_decidir, runtime.publicaciones.ultimo_error = roto, ""
    texto = await resumen_estado(runtime, enviar=False, zona=ZoneInfo("America/Montevideo"))
    assert "❌ Gemini:" in texto and "❌ Instagram: error" in texto and "sin registrar (sin intento)" in texto
    assert "Modo ensayo" in texto and "Último comentario: sin datos" in texto and "revisar: sin datos" in texto and "secreto" not in texto


async def test_el_estado_sin_modulos_opcionales_muestra_lo_minimo():
    runtime, _ = _runtime(comentarios=None, decisiones=None, publicaciones=None)
    texto = await resumen_estado(runtime, enviar=True, zona=ZoneInfo("America/Montevideo"))
    assert "sin uso desde que arrancó" in texto and "por decidir" not in texto and "por vincular" not in texto
