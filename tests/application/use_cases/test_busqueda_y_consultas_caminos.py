"""Caminos de búsqueda de programas, ficha y registro de la consulta, más sus textos asociados."""

from dataclasses import replace
from datetime import date

import pytest
from helpers import RegistroFalso, RepoProgramas, oferta, resumen

from asistente.application.respuestas import vistas
from asistente.application.use_cases.consultas import RegistrarConsultaInformacion
from asistente.application.use_cases.programas import (
    BuscarProgramas,
    FichaPrograma,
    ObtenerPrograma,
    ResolverPrograma,
)
from asistente.domain.busqueda import coincide_alias, puntaje
from asistente.domain.consulta_informacion import DatosContacto, EtapaInformacion, ProcesoInformacion
from asistente.domain.institucional import PreguntaFrecuente
from asistente.domain.programas import Categoria, Foco
from asistente.domain.reglas import EstadoInscripcion

CATALOGO = RepoProgramas(
    [resumen(1, "Maestría en Educación", "maestria"), resumen(2, "Seminario de Clima", "seminario")]
)
FOCO = Foco(Categoria.OFERTA, 1, "Maestría en Educación", "https://flacso.edu.uy/1/", True)


async def test_buscar_con_categoria_solo_considera_programas_de_esa_categoria():
    encontrados = await BuscarProgramas(CATALOGO).ejecutar("educación", Categoria.SEMINARIO)
    assert encontrados == []


async def test_buscar_con_solo_palabras_de_catalogo_no_encuentra_nada_por_palabras_ni_siglas():
    assert await BuscarProgramas(CATALOGO).ejecutar("posgrados disponibles") == []


async def test_buscar_diploma_ante_ofertas_parecidas_no_lo_sustituye_por_diplomado():
    diploma = resumen(10, "Diploma en Políticas de Salud", "diploma")
    diplomado = resumen(11, "Diplomado en Políticas de Salud y Gestión", "diplomado")
    repo = RepoProgramas([diplomado, diploma])

    encontrados = await BuscarProgramas(repo).ejecutar("Diploma")

    assert encontrados == [diploma]


async def test_consultar_diploma_cuando_solo_hay_diplomado_parecido_no_lo_resuelve_como_unico():
    diplomado = resumen(11, "Diplomado en Políticas de Salud", "diplomado")
    buscar = BuscarProgramas(RepoProgramas([diplomado]))

    coincidencias = await buscar.coincidencias("Diploma en Políticas de Salud")
    resolucion = await ResolverPrograma(buscar).ejecutar("Diploma en Políticas de Salud")

    assert coincidencias.aproximadas is True
    assert resolucion.estado == "varios" and resolucion.aproximadas is True


async def test_obtener_programa_de_una_oferta_inexistente_devuelve_none():
    assert await ObtenerPrograma(CATALOGO, lambda: date(2026, 11, 1)).ejecutar(Categoria.OFERTA, 99) is None


async def test_obtener_programa_de_un_seminario_inexistente_devuelve_none():
    assert await ObtenerPrograma(CATALOGO, lambda: date(2026, 11, 1)).ejecutar(Categoria.SEMINARIO, 99) is None


def test_puntaje_con_una_consulta_vacia_es_cero():
    assert puntaje("", "Maestría en Educación") == 0.0


@pytest.mark.parametrize(
    ("consulta", "alias", "esperado"),
    [
        ("la maestría MEDUTIC", "MEDUTIC", True),
        ("MEDUTIC", "MEDUTIC", True),
        ("MEDUTIC astrofísica cuántica", "MEDUTIC", False),
        ("info", "", False),
        ("MEDUTIC", "MEDUTIC MEDUTIC", False),
    ],
)
def test_coincide_alias_segun_si_el_resto_de_la_consulta_pertenece_al_programa(consulta, alias, esperado):
    assert coincide_alias(consulta, alias, "Maestría en Educación y TIC", "maestria") is esperado


# --- RegistrarConsultaInformacion ------------------------------------------------------


def _proceso(programa=FOCO, datos=None):
    datos = datos or DatosContacto("Lucía", "Pérez", "l@example.org")
    return ProcesoInformacion(EtapaInformacion.CONFIRMANDO, datos, programa, id_proceso="p1")


async def test_registrar_sin_programa_rechaza_sin_llamar_al_sitio():
    registro = RegistroFalso()
    resultado = await RegistrarConsultaInformacion(registro).ejecutar(_proceso(programa=None), "consola:u1", "u1")
    assert resultado.estado == "rechazada" and registro.consultas == []


async def test_registrar_con_datos_faltantes_rechaza_sin_llamar_al_sitio():
    registro = RegistroFalso()
    resultado = await RegistrarConsultaInformacion(registro).ejecutar(
        _proceso(datos=DatosContacto(nombre="Lucía")), "consola:u1", "u1"
    )
    assert resultado.estado == "rechazada" and registro.consultas == []


async def test_registrar_con_datos_completos_envia_la_consulta_con_un_id_estable_por_pedido():
    registro = RegistroFalso()
    caso = RegistrarConsultaInformacion(registro)
    await caso.ejecutar(_proceso(), "consola:u1", "u1")
    await caso.ejecutar(_proceso(), "consola:u1", "u1")
    await caso.ejecutar(replace(_proceso(), id_proceso="p2"), "consola:u1", "u1")
    a, b, c = (x.event_id for x in registro.consultas)
    assert a == b != c and a.startswith("metabot-")
    assert registro.consultas[0].mensaje == (
        "Solicita más información (fechas, precios, etc.) de «Maestría en Educación» desde el asistente."
    )


async def test_registrar_cuando_el_registro_lanza_devuelve_no_disponible():
    class Roto:
        async def registrar(self, consulta):
            raise RuntimeError("caído")

    resultado = await RegistrarConsultaInformacion(Roto()).ejecutar(_proceso(), "consola:u1", "u1")
    assert resultado.estado == "no_disponible"


# --- vistas asociadas -----------------------------------------------------------------


def test_pregunta_frecuente_cuando_la_pregunta_trae_un_importe_solo_ofrece_pedir_informacion():
    salida = vistas.pregunta_frecuente(PreguntaFrecuente(1, "¿Cuesta $ 5000 la matrícula?", "Sí."), [])
    assert salida.texto == (
        "Los precios figuran en la carta del posgrado, que le enviamos por correo al pedir información.\n\n"
        + vistas.TEXTO_FORMAS_DE_PAGO
    )
    assert salida.opciones == (vistas.PEDIR_INFORMACION,)


def test_pregunta_frecuente_cuando_toda_la_respuesta_es_un_importe_solo_ofrece_pedir_informacion():
    salida = vistas.pregunta_frecuente(PreguntaFrecuente(1, "¿Qué cuesta?", "Matrícula: $ 5000"), [])
    assert salida.texto == (
        "Los precios figuran en la carta del posgrado, que le enviamos por correo al pedir información.\n\n"
        + vistas.TEXTO_FORMAS_DE_PAGO
    )
    assert salida.opciones == (vistas.PEDIR_INFORMACION,)


def test_pregunta_frecuente_que_menciona_el_pago_agrega_el_enlace_de_formas_de_pago():
    salida = vistas.pregunta_frecuente(PreguntaFrecuente(1, "¿Se puede pagar en cuotas?", "Consulte con secretaría."), [])
    assert salida.texto.endswith("\n\n" + vistas.TEXTO_FORMAS_DE_PAGO)


def test_opciones_de_ficha_sin_url_de_programa_ofrece_solo_pedir_informacion():
    p = replace(oferta(1, "Maestría X"), url="")
    opciones = vistas.opciones_de_ficha(FichaPrograma(p, EstadoInscripcion.SIN_CONVOCATORIA, None))
    assert [o.titulo for o in opciones] == ["Pedir información"]


def test_texto_limite_de_frecuencia_cambia_si_hay_un_pedido_activo():
    assert vistas.texto_limite_frecuencia(False) == vistas.TEXTO_LIMITE_FRECUENCIA
    assert vistas.texto_limite_frecuencia(True) == vistas.TEXTO_LIMITE_FRECUENCIA_PEDIDO_ACTIVO


def test_sin_pregunta_frecuente_sobre_pagos_ofrece_las_formas_de_pago_y_la_moneda():
    salida = vistas.sin_pregunta_frecuente("inscripciones@flacso.edu.uy", "¿puedo pagar en cuotas?")
    assert salida.texto.startswith(vistas.TEXTO_FORMAS_DE_PAGO)
    assert "pesos uruguayos" in salida.texto and "dólares estadounidenses" in salida.texto
    assert salida.opciones == (vistas.PEDIR_INFORMACION,)


def test_el_texto_de_monedas_no_cuenta_como_un_arancel():
    assert not vistas.contiene_arancel(vistas.TEXTO_FORMAS_DE_PAGO)
