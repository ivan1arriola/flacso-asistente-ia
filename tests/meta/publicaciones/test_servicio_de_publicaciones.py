"""El servicio que detecta publicaciones, sugiere vínculos y avisa por Telegram (Telegram, Graph, WordPress y reloj falsos)."""

import asyncio
from datetime import UTC, datetime

import pytest

from asistente.application.comentarios import Vinculos
from asistente.interfaces.meta.publicaciones import (
    MAX_AVISOS, PAUSA_AVISOS, es_media_id, segundos_hasta_la_proxima_corrida,
)
from dobles_publicaciones import (
    AHORA, CHARLA, MAESTRIA, SEMINARIO, CatalogoCaido, EventosCaidos, InstagramFalso, TelegramFalso,
    armar_servicio, catalogo, cerrar, evento, publicacion,
)
from helpers import RepoEventos, RepoProgramas
from zoneinfo import ZoneInfo

MONTEVIDEO = ZoneInfo("America/Montevideo")


@pytest.fixture
async def construir(tmp_path):
    armados = []

    def construir(**kw):
        e = armar_servicio(tmp_path, **kw)
        armados.append(e)
        return e

    yield construir
    for e in armados:
        await cerrar(e)


async def esperar_segundo_plano(e):
    await asyncio.gather(*e.servicio._tareas)


# --- Detección ---------------------------------------------------------------------------------------


async def test_buscar_nuevas_cuando_hay_dos_publicaciones_avisa_dos_veces_y_no_las_repite(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, f"Abrimos {MAESTRIA}"), publicacion(222, "Otra")]))
    assert await e.servicio.buscar_nuevas() == (2, "")
    assert len(e.telegram.mensajes) == 2 and e.pausas == [PAUSA_AVISOS]
    assert await e.servicio.buscar_nuevas() == (0, "")
    assert len(e.telegram.mensajes) == 2


async def test_buscar_nuevas_cuando_son_de_mas_de_30_dias_o_sin_fecha_las_deja_sin_vinculo_sin_preguntar(construir):
    e = construir(instagram=InstagramFalso([publicacion(1, dias=31), publicacion(2, fecha=""), publicacion(3, dias=29)]))
    assert await e.servicio.buscar_nuevas() == (1, "")
    assert {f["publicacion_id"] for f in await e.store.listar("sin_vinculo")} == {"1", "2"}
    assert len(e.telegram.mensajes) == 1


async def test_buscar_nuevas_con_40_historicas_no_avisa_por_las_viejas_y_con_mas_de_10_recientes_deja_el_remanente(construir):
    viejas = [publicacion(1000 + i, dias=100 + i) for i in range(40)]
    recientes = [publicacion(2000 + i, f"Nueva {i}", dias=1) for i in range(12)]
    e = construir(instagram=InstagramFalso(viejas + recientes))
    assert await e.servicio.buscar_nuevas() == (MAX_AVISOS, "")
    assert len(await e.store.listar("sin_vinculo")) == 40 and len(await e.store.listar("pendiente")) == 2
    assert await e.servicio.buscar_nuevas() == (2, "")
    assert len(e.telegram.mensajes) == 12


async def test_buscar_nuevas_avisa_primero_por_las_mas_recientes(construir):
    e = construir(instagram=InstagramFalso([publicacion(1, "vieja", dias=20), publicacion(2, "nueva", dias=1)]))
    await e.servicio.buscar_nuevas()
    assert "nueva" in e.telegram.mensajes[0][0] and "vieja" in e.telegram.mensajes[1][0]


async def test_buscar_nuevas_ignora_los_ids_que_no_son_numericos(construir):
    e = construir(instagram=InstagramFalso([publicacion("abc", "x")]))
    assert await e.servicio.buscar_nuevas() == (0, "")
    assert await e.store.listar() == []


async def test_buscar_nuevas_cuando_graph_devuelve_error_lo_informa_y_no_avisa(construir):
    e = construir(instagram=InstagramFalso(error="http_401:190"))
    assert await e.servicio.buscar_nuevas() == (0, "http_401:190")
    assert "http_401:190" in e.servicio.ultimo_error and e.telegram.mensajes == []


async def test_buscar_nuevas_cuando_graph_lanza_una_excepcion_la_informa_con_su_tipo(construir):
    e = construir(instagram=InstagramFalso(error=TimeoutError()))
    assert await e.servicio.buscar_nuevas() == (0, "TimeoutError")


async def test_buscar_nuevas_cuando_telegram_falla_deja_pendientes_y_muestra_el_error(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, "Uno")]), telegram=TelegramFalso(falla_envio=True))
    assert await e.servicio.buscar_nuevas() == (0, "")
    assert (await e.store.obtener("111"))["estado"] == "pendiente"
    assert "No se pudo avisar" in e.servicio.ultimo_error and "http_400" in e.servicio.ultimo_error


async def test_buscar_nuevas_despues_de_un_fallo_de_telegram_reintenta_y_limpia_el_error(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, "Uno")]), telegram=TelegramFalso(falla_envio=True))
    await e.servicio.buscar_nuevas()
    e.telegram.falla_envio = False
    assert await e.servicio.buscar_nuevas() == (1, "") and e.servicio.ultimo_error == ""


async def test_ocupado_mientras_corre_una_busqueda_y_libre_al_terminar(construir):
    e = construir()
    assert e.servicio.ocupado is False
    async with e.servicio._en_curso:
        assert e.servicio.ocupado is True


def test_segundos_hasta_la_proxima_corrida_cuenta_hasta_las_9_hora_de_montevideo():
    assert segundos_hasta_la_proxima_corrida(datetime(2026, 11, 20, 11, 0, tzinfo=UTC), MONTEVIDEO) == 3600
    assert segundos_hasta_la_proxima_corrida(datetime(2026, 11, 20, 20, 0, tzinfo=UTC), MONTEVIDEO) == 16 * 3600
    assert segundos_hasta_la_proxima_corrida(AHORA, MONTEVIDEO) == 24 * 3600  # las 9:00 justas: la próxima es mañana


async def test_la_tarea_diaria_busca_cuando_le_toca_y_vuelve_a_dormir(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, "Uno")]))
    dormidas = []

    async def dormir(segundos):
        dormidas.append(segundos)
        if len(dormidas) > 1:
            await asyncio.Event().wait()

    e.servicio.dormir = dormir
    await e.servicio.iniciar()

    async def dos_vueltas():
        while len(dormidas) < 2:
            await asyncio.sleep(0.01)  # con 0 le quita CPU al hilo de SQLite

    await asyncio.wait_for(dos_vueltas(), 2)
    assert e.instagram.pedidos == 1 and len(e.telegram.mensajes) == 1 and dormidas[0] == 24 * 3600


async def test_la_tarea_diaria_si_la_busqueda_lanza_registra_y_sigue(construir, caplog):
    e = construir()
    llamadas = []

    async def dormir(segundos):
        llamadas.append(segundos)
        if len(llamadas) > 2:
            await asyncio.Event().wait()

    async def rota():
        raise RuntimeError("boom")

    e.servicio.dormir, e.servicio.buscar_nuevas = dormir, rota
    await e.servicio.iniciar()

    async def tres_vueltas():
        while len(llamadas) < 3:
            await asyncio.sleep(0)

    await asyncio.wait_for(tres_vueltas(), 2)  # sigue pese al fallo: no se cuelga
    assert "Falló el barrido diario de publicaciones (RuntimeError)" in caplog.text
    assert "boom" not in caplog.text


async def test_iniciar_devuelve_a_pendiente_lo_que_quedo_avisando_antes_de_un_reinicio(construir):
    e = construir()
    await e.store.insertar("111")
    await e.store.reclamar("111")
    await e.servicio.iniciar()
    assert (await e.store.obtener("111"))["estado"] == "pendiente"


async def test_close_cancela_la_tarea_diaria_y_lo_que_corre_en_segundo_plano(construir):
    e = construir()

    async def eterna():
        await asyncio.Event().wait()

    await e.servicio.iniciar()
    e.servicio.lanzar(eterna())
    await e.servicio.close()
    assert e.servicio._diaria is None and not e.servicio._tareas


# --- Por interacción ---------------------------------------------------------------------------------


async def test_registrar_interaccion_sobre_una_publicacion_desconocida_la_guarda_y_avisa_en_segundo_plano(construir):
    e = construir()
    e.instagram.por_id["111"] = publicacion(111, f"Abrimos {MAESTRIA}")
    await e.servicio.registrar_interaccion("111")
    await esperar_segundo_plano(e)
    assert len(e.telegram.mensajes) == 1 and (await e.store.obtener("111"))["estado"] == "preguntada"


async def test_registrar_interaccion_con_cinco_comentarios_simultaneos_manda_un_solo_aviso(construir):
    e = construir()
    await asyncio.gather(*(e.servicio.registrar_interaccion("111") for _ in range(5)))
    await esperar_segundo_plano(e)
    assert len(e.telegram.mensajes) == 1


@pytest.mark.parametrize("estado", ["preguntada", "etiquetada", "sin_vinculo"])
async def test_registrar_interaccion_sobre_una_publicacion_conocida_no_vuelve_a_avisar(construir, estado):
    e = construir()
    await e.store.insertar("111", estado=estado)
    await e.servicio.registrar_interaccion("111")
    await esperar_segundo_plano(e)
    assert e.telegram.mensajes == []


@pytest.mark.parametrize("identificador", ["", "historia_abc", "18100000000_x"])
async def test_registrar_interaccion_sin_media_id_numerico_no_hace_nada(construir, identificador):
    e = construir()
    await e.servicio.registrar_interaccion(identificador)
    assert await e.store.listar() == [] and e.telegram.mensajes == []


def test_es_media_id_acepta_digitos_o_pagina_guion_bajo_publicacion():
    assert es_media_id("17900000000000001") and es_media_id("100200_555")
    assert not es_media_id("") and not es_media_id("12a") and not es_media_id("100200_")


# --- Sugerencia --------------------------------------------------------------------------------------


@pytest.mark.parametrize("epigrafe,esperado", [
    (f"Inscripciones abiertas: {MAESTRIA}", ((1,), (), ())),
    (f"Nuevo seminario: {SEMINARIO}", ((), (3,), ())),
    (f"Te esperamos: {CHARLA}", ((), (), (50,))),  # el título completo
    ("Charla sobre investigar para comprender, la desigualdad y más", ((), (), (50,))),  # casi todas sus palabras
])
async def test_sugerir_encuentra_programas_seminarios_y_eventos_por_titulo_o_palabras_clave(construir, epigrafe, esperado):
    s = await construir().servicio.sugerir(epigrafe)
    assert (s.programas, s.seminarios, s.eventos) == esperado


async def test_sugerir_con_menos_de_tres_cuartos_de_las_palabras_clave_de_un_evento_no_sugiere(construir):
    assert (await construir().servicio.sugerir("Charla para comprender la desigualdad")).eventos == ()


async def test_sugerir_por_sigla_oficial_encuentra_el_programa(construir):
    assert (await construir().servicio.sugerir("Abrió MESYP")).programas == (1,)


async def test_sugerir_con_un_evento_de_una_sola_palabra_clave_no_sugiere(construir):
    e = construir(eventos=RepoEventos([evento(60, "Charla", url="", inscripcion="")]))
    assert (await e.servicio.sugerir("Charla de hoy")).eventos == ()


async def test_sugerir_sin_epigrafe_no_sugiere_nada(construir):
    assert (await construir().servicio.sugerir("")).nombres == ()


async def test_sugerir_con_wordpress_caido_devuelve_vacio(construir):
    e = construir(programas=CatalogoCaido(), eventos=EventosCaidos())
    assert (await e.servicio.sugerir(f"{MAESTRIA} y {CHARLA}")).nombres == ()


async def test_sugerir_con_solo_los_eventos_caidos_conserva_los_programas(construir):
    e = construir(eventos=EventosCaidos())
    assert (await e.servicio.sugerir(MAESTRIA)).programas == (1,)


# --- Aviso -------------------------------------------------------------------------------------------


async def test_avisar_con_sugerencia_muestra_epigrafe_enlace_sugerido_y_botones(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, f"Abrimos {MAESTRIA} y {CHARLA}")]))
    await e.servicio.buscar_nuevas()
    texto, botones = e.telegram.mensajes[0]
    assert texto.startswith("📌 Publicación nueva\n«Abrimos ") and "https://www.instagram.com/p/COD111/" in texto
    assert f"Sugerido: {MAESTRIA} · {CHARLA} (evento)" in texto
    assert botones == [[("✅ Confirmar", "p:c:111:1")], [("🔎 Elegir", "p:e:111:1"), ("∅ Sin vínculo", "p:n:111:1")]]


async def test_avisar_sin_sugerencia_no_ofrece_confirmar(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, "Un saludo cualquiera")]))
    await e.servicio.buscar_nuevas()
    texto, [fila] = e.telegram.mensajes[0]
    assert "ningún programa, seminario ni evento" in texto and [t for t, _ in fila] == ["🔎 Elegir", "∅ Sin vínculo"]


async def test_avisar_con_wordpress_caido_avisa_igual_pero_sin_sugerencia(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, MAESTRIA)]), programas=CatalogoCaido(), eventos=EventosCaidos())
    assert await e.servicio.buscar_nuevas() == (1, "")
    assert all("Confirmar" not in t for t, _ in e.telegram.mensajes[0][1][0])


async def test_avisar_sin_epigrafe_ni_enlace_los_completa_desde_graph(construir):
    e = construir()
    e.instagram.por_id["111"] = publicacion(111, f"  Abrimos\n{MAESTRIA}  ")
    await e.store.insertar("111")
    assert await e.servicio.avisar("111") is True
    fila = await e.store.obtener("111")
    assert fila["epigrafe"] == f"Abrimos {MAESTRIA}" and fila["enlace"].endswith("/COD111/")
    assert "Sugerido: " + MAESTRIA in e.telegram.mensajes[0][0]


async def test_avisar_si_graph_no_conoce_la_publicacion_avisa_sin_epigrafe(construir):
    e = construir()
    await e.store.insertar("111")
    assert await e.servicio.avisar("111") is True
    assert "sin epígrafe" in e.telegram.mensajes[0][0]


async def test_avisar_si_otra_tarea_ya_la_reclamo_no_manda_nada(construir):
    e = construir()
    await e.store.insertar("111")
    await e.store.reclamar("111")
    assert await e.servicio.avisar("111") is False and e.telegram.mensajes == []


# --- Decisiones --------------------------------------------------------------------------------------


async def armar_aviso(construir, **kw):
    e = construir(instagram=InstagramFalso([publicacion(111, f"Abrimos {MAESTRIA} y {CHARLA}")]), **kw)
    await e.servicio.buscar_nuevas()
    return e


async def test_confirmar_aplica_lo_que_mostro_el_aviso_aunque_wordpress_cambie_despues(construir):
    e = await armar_aviso(construir)
    e.servicio.catalogo, e.servicio.eventos = CatalogoCaido(), EventosCaidos()
    assert (await e.servicio.confirmar("111", "ana", 1)).ok
    fila = await e.store.obtener("111")
    assert (fila["programas"], fila["eventos"], fila["estado"]) == ([1], [50], "etiquetada")


async def test_confirmar_edita_el_aviso_con_quien_lo_hizo_y_permite_corregir(construir):
    e = await armar_aviso(construir)
    await e.servicio.confirmar("111", "ana", 1)
    [(mensaje_id, texto, botones)] = e.telegram.ediciones
    assert mensaje_id == 1001 and botones == [[("✏️ Corregir", "p:r:111:1")]]
    assert f"✅ Vinculada por ana: {MAESTRIA} · {CHARLA} (evento)" in texto


async def test_confirmar_con_el_mensaje_de_la_pulsacion_edita_ese_mensaje(construir):
    e = await armar_aviso(construir)
    await e.servicio.confirmar("111", "ana", 1, 777)
    assert e.telegram.ediciones[0][0] == 777


async def test_confirmar_una_publicacion_ya_resuelta_avisa_que_no_corresponde(construir):
    e = await armar_aviso(construir)
    await e.servicio.confirmar("111", "ana", 1)
    r = await e.servicio.confirmar("111", "beto", 1)
    assert not r.ok and "ya fue resuelta" in r.mensaje and len(e.telegram.ediciones) == 1


async def test_descartar_deja_sin_vinculo_edita_el_aviso_y_nunca_mas_se_pregunta(construir):
    e = await armar_aviso(construir)
    assert (await e.servicio.descartar("111", "ana", 1)).ok
    assert "∅ Sin vínculo, marcada por ana." in e.telegram.ediciones[0][1]
    assert await e.servicio.buscar_nuevas() == (0, "") and len(e.telegram.mensajes) == 1


async def test_descartar_una_publicacion_ya_resuelta_no_hace_nada(construir):
    e = await armar_aviso(construir)
    await e.servicio.descartar("111", "ana", 1)
    assert not (await e.servicio.descartar("111", "beto", 1)).ok


async def test_confirmar_con_wordpress_caido_nombra_lo_vinculado_por_su_id(construir):
    e = await armar_aviso(construir)
    await e.store.sugerir("111", {"programas": [1], "seminarios": [3], "eventos": [50]}, "https://x", "ep")
    e.servicio.catalogo, e.servicio.eventos = CatalogoCaido(), EventosCaidos()
    await e.servicio.confirmar("111", "ana", 1)
    assert "#1 · #3 · evento #50" in e.telegram.ediciones[0][1]


async def test_si_telegram_no_deja_editar_el_aviso_la_decision_igual_se_guarda(construir):
    e = await armar_aviso(construir, telegram=TelegramFalso(falla_edicion=True))
    assert (await e.servicio.confirmar("111", "ana", 1)).ok
    assert (await e.store.obtener("111"))["estado"] == "etiquetada"


# --- Uso de las etiquetas ----------------------------------------------------------------------------


async def test_vinculos_de_una_publicacion_etiquetada_devuelve_titulos_de_programas_y_ids_de_eventos(construir):
    e = construir()
    await e.store.insertar("111")
    await e.store.guardar("111", {"programas": [1], "seminarios": [3], "eventos": [50]}, "ana")
    assert await e.servicio.vinculos("111") == Vinculos((MAESTRIA, SEMINARIO), (50,))


async def test_vinculos_de_solo_eventos_no_consulta_el_catalogo(construir):
    e = construir(programas=CatalogoCaido())
    await e.store.insertar("111")
    await e.store.guardar("111", {"programas": [], "seminarios": [], "eventos": [50]}, "ana")
    assert await e.servicio.vinculos("111") == Vinculos((), (50,))


@pytest.mark.parametrize("estado", ["pendiente", "preguntada", "sin_vinculo"])
async def test_vinculos_de_una_publicacion_no_etiquetada_es_vacio(construir, estado):
    e = construir()
    await e.store.insertar("111", estado=estado)
    assert await e.servicio.vinculos("111") == Vinculos()


@pytest.mark.parametrize("identificador", ["999", "", "historia"])
async def test_vinculos_de_una_publicacion_desconocida_o_sin_id_numerico_es_vacio(construir, identificador):
    assert await construir().servicio.vinculos(identificador) == Vinculos()


# --- Correcciones de la revisión del bloque B ----------------------------------------------------------


def test_segundos_hasta_la_proxima_corrida_en_el_dia_del_cambio_de_hora_cuenta_horas_reales():
    nueva_york = ZoneInfo("America/New_York")  # el 1/11/2026 termina el horario de verano: de 10:00 EDT a 9:00 EST son 24 h reales
    assert segundos_hasta_la_proxima_corrida(datetime(2026, 10, 31, 14, 0, tzinfo=UTC), nueva_york) == 24 * 3600


async def test_close_cierra_tambien_el_almacen(construir):
    e = construir()
    cerrados = []
    original = e.store.close

    async def espia():
        cerrados.append(True)
        await original()

    e.store.close = espia
    await e.servicio.close()
    assert cerrados == [True]


async def test_registrar_interaccion_verificando_una_publicacion_ajena_no_la_guarda_ni_avisa(construir):
    e = construir()
    await e.servicio.registrar_interaccion("999", verificar=True)
    await esperar_segundo_plano(e)
    assert await e.store.obtener("999") is None and e.telegram.mensajes == []


async def test_registrar_interaccion_verificando_una_propia_la_guarda_con_enlace_y_epigrafe_y_avisa(construir):
    e = construir()
    e.instagram.por_id["111"] = publicacion(111, f"Abrimos  {MAESTRIA}")
    await e.servicio.registrar_interaccion("111", verificar=True)
    await esperar_segundo_plano(e)
    fila = await e.store.obtener("111")
    assert fila["enlace"] == "https://www.instagram.com/p/COD111/" and fila["epigrafe"] == f"Abrimos {MAESTRIA}"
    assert len(e.telegram.mensajes) == 1


async def test_registrar_interaccion_verificando_una_ya_conocida_no_consulta_graph(construir):
    e = construir()
    await e.store.insertar("111", estado="etiquetada")
    e.instagram.obtener_publicacion = None  # si se llamara, fallaría
    await e.servicio.registrar_interaccion("111", verificar=True)
    assert e.telegram.mensajes == []


async def test_avisar_si_se_resolvio_en_el_panel_mientras_se_enviaba_cierra_el_aviso(construir):
    e = construir()
    await e.store.insertar("111", "https://www.instagram.com/p/COD111/", f"Abrimos {MAESTRIA}")
    enviar = e.telegram.enviar_con_botones

    async def enviar_y_resolver(texto, botones):
        await e.store.guardar("111", {"programas": [1], "seminarios": [], "eventos": []}, "ana")
        return await enviar(texto, botones)

    e.telegram.enviar_con_botones = enviar_y_resolver
    assert await e.servicio.avisar("111") is True
    assert (await e.store.obtener("111"))["estado"] == "etiquetada"
    mensaje_id, texto, botones = e.telegram.ediciones[-1]
    assert mensaje_id == 1001 and "✅ Vinculada por ana:" in texto and "Ya resuelta" not in texto
    assert botones == [[("✏️ Corregir", "p:r:111:1")]]


async def test_vinculos_con_un_evento_que_ya_paso_lo_descarta(construir):
    e = construir()
    await e.store.insertar("111")
    await e.store.guardar("111", {"programas": [], "seminarios": [], "eventos": [50, 77]}, "ana")
    assert await e.servicio.vinculos("111") == Vinculos((), (50,))


async def test_vinculos_con_los_eventos_caidos_conserva_los_guardados(construir):
    e = construir(eventos=EventosCaidos())
    await e.store.insertar("111")
    await e.store.guardar("111", {"programas": [], "seminarios": [], "eventos": [50, 77]}, "ana")
    assert await e.servicio.vinculos("111") == Vinculos((), (50, 77))


async def test_avisar_si_se_descarto_en_telegram_mientras_se_enviaba_deja_la_linea_de_quien_decidio(construir):
    e = construir()
    await e.store.insertar("111", "https://www.instagram.com/p/COD111/", f"Abrimos {MAESTRIA}")
    enviar = e.telegram.enviar_con_botones

    async def enviar_y_descartar(texto, botones):
        await e.store.descartar("111", "beto", 1)
        return await enviar(texto, botones)

    e.telegram.enviar_con_botones = enviar_y_descartar
    assert await e.servicio.avisar("111") is True
    assert e.telegram.ediciones[-1][1].endswith("∅ Sin vínculo, marcada por beto.")


async def test_avisar_cuando_la_excepcion_trae_texto_libre_no_lo_guarda_en_el_ultimo_error(construir):
    e = construir()
    await e.store.insertar("111", "https://www.instagram.com/p/COD111/", "x")

    async def rota(texto, botones):
        raise RuntimeError("token=SECRETO")

    e.telegram.enviar_con_botones = rota
    assert await e.servicio.avisar("111") is False
    assert e.servicio.ultimo_error == "No se pudo avisar de una publicación (RuntimeError)"


async def test_vinculos_cuando_el_evento_de_hoy_ya_empezo_no_lo_cuenta_como_vigente(construir):
    from datetime import timedelta

    from dataclasses import replace

    ya_empezo = replace(evento(50), inicio=AHORA - timedelta(hours=2))  # el sitio lo devuelve por ser de hoy
    e = construir(eventos=RepoEventos([ya_empezo]))
    await e.store.insertar("111")
    await e.store.guardar("111", {"programas": [], "seminarios": [], "eventos": [50]}, "ana")
    assert await e.servicio.vinculos("111") == Vinculos((), ())


async def reenviar_con_otra_sugerencia(e):
    """El primer aviso llegó a Telegram pero se perdió la respuesta: vuelve a pendiente y el segundo sugiere otra cosa."""
    await e.store.insertar("111", "https://www.instagram.com/p/COD111/", f"Abrimos {MAESTRIA}")
    enviar = e.telegram.enviar_con_botones

    async def perder_la_respuesta(texto, botones):
        await enviar(texto, botones)
        return None, "timeout"

    e.telegram.enviar_con_botones = perder_la_respuesta
    assert await e.servicio.avisar("111") is False
    e.telegram.enviar_con_botones = enviar
    e.servicio.catalogo = catalogo()  # el primer aviso se calculó con el catálogo vacío; el segundo, con programas
    assert await e.servicio.avisar("111") is True


async def test_pulsar_el_boton_de_un_aviso_reemplazado_se_rechaza_no_guarda_y_cierra_ese_mensaje(construir):
    e = construir(programas=RepoProgramas([]))
    await reenviar_con_otra_sugerencia(e)
    assert [b[0][0][1] for _, b in e.telegram.mensajes][-1] == "p:c:111:2"
    r = await e.servicio.confirmar("111", "ana", 1, 555)
    assert not r.ok and r.mensaje == "Ese aviso fue reemplazado por uno más nuevo."
    fila = await e.store.obtener("111")
    assert fila["estado"] == "preguntada" and fila["programas"] == []
    assert e.telegram.ediciones[-1][0] == 555 and e.telegram.ediciones[-1][2] is None
    r = await e.servicio.descartar("111", "ana", 1)
    assert not r.ok and (await e.store.obtener("111"))["estado"] == "preguntada" and len(e.telegram.ediciones) == 1


async def test_pulsar_el_boton_del_aviso_vigente_guarda_lo_que_ese_aviso_mostro(construir):
    e = construir(programas=RepoProgramas([]))
    await reenviar_con_otra_sugerencia(e)
    assert (await e.servicio.confirmar("111", "ana", 2, 1002)).ok
    fila = await e.store.obtener("111")
    assert fila["estado"] == "etiquetada" and fila["programas"] == [1]


async def test_pulsar_un_boton_sin_intento_se_rechaza_como_aviso_reemplazado(construir):
    e = await armar_aviso(construir)
    r = await e.servicio.confirmar("111", "ana", None)
    assert not r.ok and r.mensaje == "Ese aviso fue reemplazado por uno más nuevo."
    assert (await e.store.obtener("111"))["estado"] == "preguntada"


async def test_el_callback_data_mas_largo_entra_en_64_bytes(construir):
    e = construir()
    botones = e.servicio.botones("9" * 40, 999_999_999, True)
    assert max(len(d.encode()) for fila in botones for _, d in fila) <= 64


async def test_una_publicacion_de_facebook_se_consulta_con_el_cliente_de_la_pagina(tmp_path):
    e = armar_servicio(tmp_path)
    facebook = InstagramFalso()
    facebook.por_id["100200_555"] = publicacion(555, "Diplomado DEPPI")
    e.servicio.facebook = facebook
    await e.servicio.registrar_interaccion("100200_555", verificar=True)
    await asyncio.gather(*e.servicio._tareas)
    fila = await e.store.obtener("100200_555")
    assert fila["epigrafe"] == "Diplomado DEPPI" and len(e.telegram.mensajes) == 1
    assert e.instagram.por_id == {}  # el cliente de Instagram no se usó para un id de Facebook
    await cerrar(e)


# --- Anuncios de Facebook en el barrido diario --------------------------------------------------------


async def test_buscar_nuevas_incluye_las_publicaciones_de_los_anuncios_activos(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, "De Instagram")]))
    e.servicio.anuncios = InstagramFalso([publicacion("100200_555", "Anuncio DEPPI")])
    assert await e.servicio.buscar_nuevas() == (2, "")
    assert (await e.store.obtener("100200_555"))["estado"] != "pendiente"


async def test_un_anuncio_activo_creado_hace_meses_se_avisa_igual(construir):
    e = construir(instagram=InstagramFalso([publicacion(1, dias=40)]))
    e.servicio.anuncios = InstagramFalso([publicacion("100200_7", "Anuncio viejo", dias=90)])
    assert await e.servicio.buscar_nuevas() == (1, "")
    assert (await e.store.obtener("1"))["estado"] == "sin_vinculo"
    assert (await e.store.obtener("100200_7"))["estado"] != "sin_vinculo"


async def test_buscar_nuevas_si_los_anuncios_fallan_avisa_lo_de_instagram_y_muestra_el_error(construir):
    e = construir(instagram=InstagramFalso([publicacion(111, "Uno")]))
    e.servicio.anuncios = InstagramFalso(error="http_403:200")
    assert await e.servicio.buscar_nuevas() == (1, "")
    assert e.servicio.ultimo_error == "Anuncios (http_403:200)"


async def test_buscar_nuevas_si_fallan_las_dos_fuentes_devuelve_el_primer_error(construir):
    e = construir(instagram=InstagramFalso(error="http_401:190"))
    e.servicio.anuncios = InstagramFalso(error=TimeoutError())
    assert await e.servicio.buscar_nuevas() == (0, "http_401:190")
    assert e.servicio.ultimo_error == "Instagram (http_401:190); Anuncios (TimeoutError)"


async def test_buscar_nuevas_sin_nada_que_avisar_muestra_el_error_de_los_anuncios_una_sola_vez(construir):
    e = construir(instagram=InstagramFalso([]))
    e.servicio.anuncios = InstagramFalso(error="http_403:200")
    assert await e.servicio.buscar_nuevas() == (0, "")
    assert e.servicio.ultimo_error == "Anuncios (http_403:200)"
