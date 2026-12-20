"""/ver: recorrer todas las publicaciones, abrir una (o pegar su enlace) y vincularla a mano."""

from types import SimpleNamespace

import pytest

from asistente.infrastructure.meta.publicaciones import MAX_EPIGRAFE
from asistente.interfaces.meta.telegram import AYUDA, DespachadorTelegram
from dobles_publicaciones import MAESTRIA, InstagramFalso, armar_servicio, cerrar, publicacion
from test_controles_por_telegram import datos, escribir, rotulos, tocar

VACIO = {"programas": [], "seminarios": [], "eventos": []}


@pytest.fixture
async def e(tmp_path):
    e = armar_servicio(tmp_path, instagram=InstagramFalso())
    e.despachador = DespachadorTelegram(e.telegram, frozenset({"42"}), None, e.servicio)
    yield e
    await cerrar(e)


async def barrer(e, *lista):
    e.instagram.publicaciones = list(lista)
    await e.servicio.buscar_nuevas()


async def test_ver_lista_lo_pendiente_con_fecha_y_cuenta_cada_grupo(e):
    await barrer(e, publicacion(111, "Primera", dias=2), publicacion(222, "x" * 90, dias=1), publicacion(333, "Vieja", dias=60))
    await escribir(e, "/ver")
    texto, botones = e.telegram.mensajes[-1]
    assert "Pendientes (1 de 1)" in texto and "2. 18/11/26 · Primera" in texto
    assert f"1. 19/11/26 · {'x' * 69}…" in texto
    assert datos(botones) == ["p:o:222", "p:o:111", "p:t:p0", "p:t:v0", "p:t:s0"]
    assert rotulos(botones)[-3:] == ["• Pendientes (2)", "Vinculadas (0)", "Sin vínculo (1)"]


async def test_una_descartada_por_vieja_se_abre_y_se_vincula_a_mano(e):
    await barrer(e, publicacion(333, "Vieja", dias=60))
    await escribir(e, "/ver")  # sin pendientes, empieza por el primer grupo con algo
    assert "Sin vínculo (1 de 1)" in e.telegram.mensajes[-1][0]
    assert await tocar(e, "p:o:333") == ""
    texto, botones = e.telegram.mensajes[-1]
    assert "era vieja" in texto and (rotulos(botones), datos(botones)) == (["🔎 Vincular"], ["p:r:333:0"])
    assert (await e.store.obtener("333"))["estado"] == "sin_vinculo"  # mirar no la reabre
    await tocar(e, "p:r:333:0", mensaje=1002)
    assert datos(e.telegram.ediciones[-1][2])[0] == "p:l:333:1:o0"  # va directo a elegir
    await tocar(e, "p:v:333:1:o1", mensaje=1002)
    assert await tocar(e, "p:c:333:1", mensaje=1002) == "Vinculada."
    assert (await e.servicio.vinculos("333")).programas == (MAESTRIA,)


async def test_abrir_una_pendiente_reemplaza_su_aviso(e):
    await barrer(e, publicacion(111, "Un saludo"))
    assert await tocar(e, "p:o:111") == ""
    assert "Publicación pendiente" in e.telegram.mensajes[-1][0] and "p:e:111:2" in datos(e.telegram.mensajes[-1][1])
    assert e.telegram.ediciones[-1][0] == 1001 and e.telegram.ediciones[-1][2] is None


async def test_abrir_una_vinculada_muestra_su_vinculo(e):
    await e.store.insertar("111", "https://www.instagram.com/p/COD111/", "Un saludo")
    await e.store.guardar("111", {**VACIO, "programas": [1]}, "ana")
    await tocar(e, "p:o:111")
    texto, botones = e.telegram.mensajes[-1]
    assert f"Vinculada por ana: {MAESTRIA}" in texto and rotulos(botones) == ["✏️ Corregir"]


async def test_la_lista_se_pagina_sin_repetir_y_una_pagina_de_mas_muestra_la_ultima(e):
    for i in range(1, 19):
        await e.store.insertar(str(i), estado="sin_vinculo")
    vistas = []
    for p in range(3):
        assert await tocar(e, f"p:t:s{p}") == ""
        _, texto, botones = e.telegram.ediciones[-1]
        assert f"({p + 1} de 3)" in texto and "sin fecha · sin epígrafe" in texto
        vistas += [d for d in datos(botones) if d.startswith("p:o:")]
    assert len(vistas) == len(set(vistas)) == 18
    await tocar(e, "p:t:s99")
    assert "(3 de 3)" in e.telegram.ediciones[-1][1] and "p:t:s1" in datos(e.telegram.ediciones[-1][2])
    await tocar(e, "p:t:v0")
    assert "No hay ninguna." in e.telegram.ediciones[-1][1]


async def test_el_mensaje_y_los_botones_entran_en_los_limites_de_telegram(e):
    for i in range(10, 18):
        await e.store.insertar(str(i) * 20, epigrafe="x" * MAX_EPIGRAFE)
    await escribir(e, "/ver")
    texto, botones = e.telegram.mensajes[-1]
    assert len(texto) < 4096 and max(len(d.encode()) for d in datos(botones)) <= 64


@pytest.mark.parametrize("texto", ["https://www.instagram.com/p/COD111/?igsh=x", "mirá instagram.com/reel/COD111",
                                   "https://www.instagram.com/flacso.uruguay/p/COD111/"])
async def test_pegar_el_enlace_abre_la_publicacion_guardada(e, texto):
    await barrer(e, publicacion(111, "Vieja", dias=60))
    await escribir(e, texto)
    assert datos(e.telegram.mensajes[-1][1]) == ["p:r:111:0"]


async def test_pegar_un_enlace_que_no_estaba_guardado_la_trae_de_instagram(e):
    e.instagram.por_id["COD777"] = publicacion(777, "Un  saludo", dias=90)
    await escribir(e, "https://www.instagram.com/p/COD777/")
    fila = await e.store.obtener("777")
    assert fila["estado"] == "preguntada" and fila["epigrafe"] == "Un saludo" and fila["fecha"]
    assert "p:e:777:1" in datos(e.telegram.mensajes[-1][1])


async def test_un_enlace_ajeno_o_con_otras_mayusculas_no_abre_nada(e):
    await barrer(e, publicacion(111, "Vieja", dias=60))
    await escribir(e, "https://www.instagram.com/p/cod111/")
    assert "No encontré" in e.telegram.textos[-1] and e.telegram.mensajes == []


async def test_lo_que_no_existe_o_telegram_rechaza_se_explica(e, caplog):
    await escribir(e, "/ver")
    assert "Todavía no hay publicaciones" in e.telegram.textos[-1]
    assert await tocar(e, "p:o:999") == "No encontré esa publicación."
    await e.store.insertar("111", estado="sin_vinculo")
    e.telegram.falla_envio = e.telegram.falla_edicion = True
    assert "Telegram no aceptó" in await tocar(e, "p:o:111")
    assert "No pude actualizar la lista" in await tocar(e, "p:t:s0")
    await escribir(e, "/ver")
    assert "No se pudo mandar la lista" in caplog.text


async def test_sin_autorizacion_no_se_ve_ni_se_abre_nada(e):
    await e.store.insertar("111", "https://www.instagram.com/p/COD111/", estado="sin_vinculo")
    for dato in ("p:o:111", "p:t:s0"):
        assert "7" in await tocar(e, dato, usuario=7)
    for texto in ("/ver", "https://www.instagram.com/p/COD111/"):
        await escribir(e, texto, usuario=7)
    assert e.telegram.mensajes == [] and e.telegram.ediciones == [] and len(e.telegram.textos) == 2


async def test_sin_el_modulo_de_publicaciones_ver_y_los_enlaces_se_ignoran(e):
    e.despachador = DespachadorTelegram(e.telegram, frozenset({"42"}), SimpleNamespace(), None)
    for texto in ("/ver", "https://www.instagram.com/p/COD111/"):
        await escribir(e, texto)
    assert e.telegram.textos == [] and "/ver" in AYUDA
