"""Reglas de negocio de ofertas y seminarios.

Reproducen las reglas del plugin de WordPress para que el asistente nunca
contradiga lo que muestra el sitio.
"""

from datetime import date
from enum import StrEnum

from asistente.domain.programas import Cohorte, Edicion, Oferta, Seminario


class EstadoInscripcion(StrEnum):
    ABIERTA = "abierta"
    CERRADA = "cerrada"
    SIN_CONVOCATORIA = "sin_convocatoria"


def cohorte_mas_reciente(cohortes: tuple[Cohorte, ...]) -> Cohorte | None:
    """La cohorte publicada de mayor numeración, esté abierta o cerrada."""
    publicadas = [c for c in cohortes if c.publicada]
    if not publicadas:
        return None
    return max(publicadas, key=lambda c: (c.numero, c.fecha_inicio or date.min, c.id))


def edicion_es_vigente(edicion: Edicion, hoy: date) -> bool:
    """Una edición cancelada, finalizada o sin fechas nunca es vigente."""
    if not edicion.publicada:
        return False
    if edicion.estado == "planificada":
        return edicion.fecha_inicio is not None and edicion.fecha_inicio >= hoy
    if edicion.estado == "en_curso":
        return edicion.fecha_fin is not None and edicion.fecha_fin >= hoy
    return False


def edicion_vigente(ediciones: tuple[Edicion, ...], hoy: date) -> Edicion | None:
    """Prioridad: preinscripción abierta, en curso, planificada más próxima."""
    elegibles = [e for e in ediciones if edicion_es_vigente(e, hoy)]
    for criterio in (
        lambda e: e.preinscripcion_abierta,
        lambda e: e.estado == "en_curso",
    ):
        for edicion in elegibles:
            if criterio(edicion):
                return edicion
    planificadas = sorted(
        (e for e in elegibles if e.estado == "planificada"),
        key=lambda e: e.fecha_inicio or date.max,
    )
    return planificadas[0] if planificadas else None


def inscripcion_de_oferta(oferta: Oferta) -> tuple[EstadoInscripcion, Cohorte | None]:
    cohorte = cohorte_mas_reciente(oferta.cohortes)
    if cohorte is None:
        return EstadoInscripcion.SIN_CONVOCATORIA, None
    estado = EstadoInscripcion.ABIERTA if cohorte.preinscripcion_abierta else EstadoInscripcion.CERRADA
    return estado, cohorte


def inscripcion_de_seminario(
    seminario: Seminario, hoy: date
) -> tuple[EstadoInscripcion, Edicion | None]:
    edicion = edicion_vigente(seminario.ediciones, hoy)
    if edicion is None:
        return EstadoInscripcion.SIN_CONVOCATORIA, None
    estado = EstadoInscripcion.ABIERTA if edicion.preinscripcion_abierta else EstadoInscripcion.CERRADA
    return estado, edicion
