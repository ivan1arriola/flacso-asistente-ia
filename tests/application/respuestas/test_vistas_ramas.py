"""Ramas de `vistas.py` que no recorren las respuestas del catálogo: textos exactos."""

from dataclasses import replace
from datetime import date

import pytest
from helpers import cohorte, oferta, seminario

from asistente.application.respuestas import vistas
from asistente.application.respuestas.vistas import (
    _contenido_publicado,
    _parrafos,
    _separar_oraciones,
    ficha,
    origen_referencia,
)
from asistente.application.use_cases.programas import FichaPrograma
from asistente.domain.reglas import EstadoInscripcion

ABIERTA = EstadoInscripcion.ABIERTA
ARANCELES = vistas._TEXTO_ARANCELES


def test_separar_oraciones_cuando_la_linea_esta_vacia_no_devuelve_oraciones():
    assert _separar_oraciones("") == []


def test_parrafos_cuando_hay_varias_lineas_en_blanco_seguidas_no_crea_parrafos_vacios():
    assert _parrafos("a\n\n\nb") == [["a"], ["b"]]


def test_parrafos_cuando_el_texto_esta_vacio_devuelve_lista_vacia():
    assert _parrafos("") == []


def test_contenido_publicado_cuando_el_parrafo_de_varias_lineas_tiene_arancel_lo_descarta():
    texto = "Intro del programa.\n\nMatrícula: $ 5000\nCuota: $ 3000"
    assert _contenido_publicado(texto) == f"Intro del programa. {ARANCELES}"


def test_contenido_publicado_cuando_todo_es_arancel_devuelve_solo_el_aviso():
    assert _contenido_publicado("Matrícula: $ 5000") == ARANCELES


def test_contenido_publicado_cuando_queda_mas_de_un_parrafo_separa_con_salto_de_linea():
    texto = "Uno.\n\nDos.\n\nMatrícula: $ 5000"
    assert _contenido_publicado(texto) == f"Uno.\n\nDos.\n{ARANCELES}"


@pytest.mark.parametrize(
    ("tipo", "titulo", "esperado"),
    [
        ("historia", "", "(respondió a la historia)"),
        ("publicacion", "Maestría X", "(compartió la publicación de «Maestría X»)"),
        ("anuncio", "Maestría X", "(llegó desde el anuncio «Maestría X»)"),
    ],
)
def test_origen_referencia_segun_tipo_y_titulo(tipo, titulo, esperado):
    assert origen_referencia(tipo, titulo) == esperado


def _ficha(programa, convocatoria=None, estado=ABIERTA):
    return FichaPrograma(programa, estado, convocatoria)


M = oferta(1, "Maestría X")
SIN_DATOS = replace(
    oferta(2, "Diploma Y", tipo="diploma"),
    duracion_meses=0, carga_horaria=0, creditos=0, requisitos_ingreso="", perfil_ingreso="",
    reconocido_mec=False, presentacion="",
)
SIN_COHORTE = (EstadoInscripcion.SIN_CONVOCATORIA, None)


def _sin(que):
    return f"No hay información publicada sobre {que} de «Diploma Y». Para consultarlo, escriba a programa@flacso.edu.uy."


def test_ficha_requisitos_cuando_solo_hay_perfil_muestra_solo_el_perfil():
    p = replace(M, requisitos_ingreso="", perfil_ingreso="Docentes.")
    assert ficha(_ficha(p), "requisitos", "") == "Maestría X\n\nPerfil de ingreso:\nDocentes."


def test_ficha_requisitos_cuando_hay_ambos_muestra_requisitos_y_perfil():
    p = replace(M, perfil_ingreso="Docentes.")
    assert ficha(_ficha(p), "requisitos", "") == (
        "Maestría X\n\nRequisitos de ingreso:\nTítulo universitario.\n\nPerfil de ingreso:\nDocentes."
    )


@pytest.mark.parametrize(
    ("aspecto", "que"),
    [
        ("requisitos", "los requisitos"),
        ("modalidad", "la modalidad"),
        ("fechas", "las fechas"),
        ("duracion", "la duración"),
        ("reconocimiento", "el reconocimiento"),
    ],
)
def test_ficha_sin_el_dato_publicado_lo_dice_y_deriva_al_correo(aspecto, que):
    assert ficha(_ficha(SIN_DATOS, None, EstadoInscripcion.SIN_CONVOCATORIA), aspecto, "") == _sin(que)


def test_ficha_modalidad_cuando_la_convocatoria_la_informa_la_muestra():
    assert ficha(_ficha(M, cohorte()), "modalidad", "") == "Maestría X\n\nModalidad: Virtual"


def test_ficha_fechas_con_inicio_y_fin_los_muestra_y_agrega_el_estado():
    c = replace(cohorte(), fecha_fin=date(2027, 12, 1))
    assert ficha(_ficha(M, c), "fechas", "") == (
        "Maestría X\n\nCohorte III, inicio el 07/04/2027, fin el 01/12/2027.\nLa preinscripción está abierta."
    )


def test_ficha_fechas_cuando_la_convocatoria_no_tiene_fechas_solo_muestra_el_nombre():
    c = replace(cohorte(), fecha_inicio=None)
    assert ficha(_ficha(M, c), "inscripcion", "") == (
        "Maestría X\n\nLa preinscripción está abierta. (Cohorte III)"
    )


def test_ficha_inscripcion_sin_convocatoria_no_agrega_parentesis():
    assert ficha(_ficha(M, None, EstadoInscripcion.SIN_CONVOCATORIA), "inscripcion", "") == (
        "Maestría X\n\nPor el momento no hay una convocatoria publicada."
    )


def test_ficha_duracion_de_oferta_muestra_duracion_carga_y_creditos():
    assert ficha(_ficha(M), "duracion", "") == "Maestría X\n\nDuración: 24 meses · Carga horaria: 600 horas · Créditos: 60"


def test_ficha_duracion_de_seminario_no_muestra_meses():
    s = replace(seminario(5, "Seminario Z"), creditos=0)
    assert ficha(_ficha(s), "duracion", "") == "Seminario Z\n\nCarga horaria: 30 horas"


def test_ficha_reconocimiento_de_oferta_reconocida_por_el_mec():
    assert ficha(_ficha(M), "reconocimiento", "") == "Maestría X\n\nEs una propuesta reconocida por el MEC."


@pytest.mark.parametrize(
    ("maestria", "doctorado", "destino"),
    [(True, False, "una maestría"), (False, True, "un doctorado"), (True, True, "una maestría o un doctorado")],
)
def test_ficha_reconocimiento_de_seminario_indica_a_que_se_acredita(maestria, doctorado, destino):
    s = replace(seminario(5, "Seminario Z"), acredita_maestria=maestria, acredita_doctorado=doctorado)
    assert ficha(_ficha(s), "reconocimiento", "") == (
        f"Seminario Z\n\nSegún sus datos, puede acreditarse a {destino}. "
        "Que se reconozca depende de la maestría o el doctorado de destino."
    )


def test_ficha_reconocimiento_de_seminario_que_no_acredita_deriva_al_correo():
    s = seminario(5, "Seminario Z")
    assert ficha(_ficha(s), "reconocimiento", "ins@x.uy") == (
        "No hay información publicada sobre el reconocimiento de «Seminario Z». Para consultarlo, escriba a ins@x.uy."
    )


def test_ficha_general_sin_datos_solo_muestra_titulo_tipo_y_estado():
    assert ficha(_ficha(SIN_DATOS, None, EstadoInscripcion.SIN_CONVOCATORIA), "general", "") == (
        "Diploma Y\nDiploma\n\nPor el momento no hay una convocatoria publicada."
    )


def test_ficha_general_completa_incluye_presentacion_cursada_modalidad_y_fechas():
    assert ficha(_ficha(M, cohorte()), "general", "") == (
        "Maestría X\nMaestría\n\nPresentación del programa.\n\n"
        "Duración: 24 meses · Carga horaria: 600 horas · Créditos: 60\n\nModalidad: Virtual\n\n"
        "Cohorte III, inicio el 07/04/2027\n\nLa preinscripción está abierta."
    )
