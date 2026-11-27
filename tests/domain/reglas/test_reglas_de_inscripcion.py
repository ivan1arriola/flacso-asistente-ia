"""Reglas de inscripción de ofertas y seminarios: una por camino."""

from dataclasses import replace
from datetime import date

from helpers import cohorte, oferta, seminario

from asistente.domain.reglas import (
    EstadoInscripcion,
    cohorte_mas_reciente,
    edicion_es_vigente,
    edicion_vigente,
    inscripcion_de_oferta,
    inscripcion_de_seminario,
)

HOY = date(2026, 11, 1)


def _edicion(**campos):
    return replace(seminario(1, "S").ediciones[0], **campos)


def test_cohorte_mas_reciente_sin_cohortes_publicadas_devuelve_none():
    assert cohorte_mas_reciente((replace(cohorte(), publicada=False),)) is None


def test_cohorte_mas_reciente_elige_la_de_mayor_numero_abierta_o_cerrada():
    vieja, nueva = cohorte(abierta=True, numero=2), cohorte(abierta=False, numero=3)
    assert cohorte_mas_reciente((vieja, nueva)) is nueva


def test_edicion_no_publicada_no_es_vigente():
    assert not edicion_es_vigente(_edicion(publicada=False), HOY)


def test_edicion_planificada_es_vigente_si_empieza_hoy_o_despues():
    assert edicion_es_vigente(_edicion(estado="planificada", fecha_inicio=HOY), HOY)
    assert not edicion_es_vigente(_edicion(estado="planificada", fecha_inicio=date(2026, 10, 31)), HOY)


def test_edicion_planificada_sin_fecha_de_inicio_no_es_vigente():
    assert not edicion_es_vigente(_edicion(estado="planificada", fecha_inicio=None), HOY)


def test_edicion_en_curso_es_vigente_si_termina_hoy_o_despues():
    assert edicion_es_vigente(_edicion(estado="en_curso", fecha_fin=HOY), HOY)
    assert not edicion_es_vigente(_edicion(estado="en_curso", fecha_fin=date(2026, 10, 31)), HOY)


def test_edicion_en_curso_sin_fecha_de_fin_no_es_vigente():
    assert not edicion_es_vigente(_edicion(estado="en_curso", fecha_fin=None), HOY)


def test_edicion_cancelada_o_finalizada_nunca_es_vigente():
    assert not edicion_es_vigente(_edicion(estado="cancelada"), HOY)
    assert not edicion_es_vigente(_edicion(estado="finalizada", fecha_fin=date(2027, 1, 1)), HOY)


def test_edicion_vigente_sin_elegibles_devuelve_none():
    assert edicion_vigente((_edicion(estado="cancelada"),), HOY) is None


def test_edicion_vigente_prefiere_la_de_preinscripcion_abierta():
    cerrada = _edicion(id=1, preinscripcion_abierta=False, fecha_inicio=date(2026, 11, 2))
    abierta = _edicion(id=2, preinscripcion_abierta=True, fecha_inicio=date(2027, 3, 1))
    assert edicion_vigente((cerrada, abierta), HOY) is abierta


def test_edicion_vigente_sin_abiertas_prefiere_la_que_esta_en_curso():
    planificada = _edicion(id=1, preinscripcion_abierta=False, fecha_inicio=date(2026, 11, 2))
    en_curso = _edicion(id=2, preinscripcion_abierta=False, estado="en_curso", fecha_fin=date(2026, 12, 1))
    assert edicion_vigente((planificada, en_curso), HOY) is en_curso


def test_edicion_vigente_sin_abiertas_ni_en_curso_toma_la_planificada_mas_proxima():
    lejana = _edicion(id=1, preinscripcion_abierta=False, fecha_inicio=date(2027, 5, 1))
    cercana = _edicion(id=2, preinscripcion_abierta=False, fecha_inicio=date(2026, 12, 1))
    assert edicion_vigente((lejana, cercana), HOY) is cercana


def test_inscripcion_de_oferta_sin_cohortes_es_sin_convocatoria():
    assert inscripcion_de_oferta(oferta(1, "M", cohortes=())) == (EstadoInscripcion.SIN_CONVOCATORIA, None)


def test_inscripcion_de_oferta_abierta_o_cerrada_segun_la_cohorte_mas_reciente():
    abierta = oferta(1, "M", abierta=True)
    cerrada = oferta(1, "M", abierta=False)
    assert inscripcion_de_oferta(abierta)[0] is EstadoInscripcion.ABIERTA
    assert inscripcion_de_oferta(cerrada)[0] is EstadoInscripcion.CERRADA


def test_inscripcion_de_seminario_sin_edicion_vigente_es_sin_convocatoria():
    s = replace(seminario(1, "S"), ediciones=())
    assert inscripcion_de_seminario(s, HOY) == (EstadoInscripcion.SIN_CONVOCATORIA, None)


def test_inscripcion_de_seminario_abierta_o_cerrada_segun_la_edicion_vigente():
    abierta = replace(seminario(1, "S"), ediciones=(_edicion(preinscripcion_abierta=True),))
    cerrada = replace(seminario(1, "S"), ediciones=(_edicion(preinscripcion_abierta=False),))
    assert inscripcion_de_seminario(abierta, HOY)[0] is EstadoInscripcion.ABIERTA
    assert inscripcion_de_seminario(cerrada, HOY)[0] is EstadoInscripcion.CERRADA
