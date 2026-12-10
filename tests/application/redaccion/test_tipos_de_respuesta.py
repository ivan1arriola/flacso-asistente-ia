"""Cada respuesta del catálogo declara quién escribe su texto."""

from asistente.application.respuestas import informacion, institucional, programas, saludo
from asistente.application.respuestas.base import Plantilla, TipoRespuesta

_MODULOS = (informacion, institucional, programas, saludo)


def _plantillas() -> dict[str, type[Plantilla]]:
    return {
        c.name: c for m in _MODULOS for c in vars(m).values()
        if isinstance(c, type) and issubclass(c, Plantilla) and c.__module__ == m.__name__
    }


def test_todas_las_plantillas_declaran_su_tipo():
    sin_tipo = [n for n, c in _plantillas().items() if "respuesta" not in vars(c)]
    assert sin_tipo == []


def test_clasificacion_de_las_respuestas():
    por_tipo: dict[TipoRespuesta, set[str]] = {}
    for nombre, clase in _plantillas().items():
        por_tipo.setdefault(clase.respuesta, set()).add(nombre)
    assert por_tipo == {
        # El código escribe siempre: saludos, contacto y el pedido de datos con consentimiento.
        TipoRespuesta.FIJA: {"saludo", "fuera_de_alcance", "contacto", "pedir_informacion"},
        TipoRespuesta.SELECCION: {
            "buscar_programas", "proximas_convocatorias", "elegir_programa", "vinculos_publicacion",
        },
        # La IA elige entre la prehecha y una redactada.
        TipoRespuesta.INFORMATIVA: {"ficha_programa", "preguntas_frecuentes", "convenios", "eventos"},
    }
