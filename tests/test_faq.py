from asistente.application.use_cases.institucional import BuscarPreguntasFrecuentes
from asistente.domain.institucional import Convenio, PreguntaFrecuente


class InstitucionalFalso:
    def __init__(self, preguntas: list[PreguntaFrecuente]) -> None:
        self._preguntas = preguntas

    async def preguntas_frecuentes(self) -> list[PreguntaFrecuente]:
        return self._preguntas

    async def convenios(self) -> list[Convenio]:
        return []


async def test_inscripcion_no_confunde_requisitos_con_costo_del_titulo():
    costo = PreguntaFrecuente(1, "¿Los títulos y su envío tienen costo?", "Sí, se abona el envío.")
    requisito = PreguntaFrecuente(2, "¿Necesito título de grado para inscribirme?", "Consulte los requisitos del programa.")
    buscar = BuscarPreguntasFrecuentes(InstitucionalFalso([costo, requisito]))

    assert await buscar.ejecutar("¿Puedo inscribirme sin título de grado?") == [requisito]


async def test_consulta_sin_relacion_no_devuelve_preguntas():
    pregunta = PreguntaFrecuente(1, "¿Cómo puedo pagar el envío?", "Consulte por correo.")
    buscar = BuscarPreguntasFrecuentes(InstitucionalFalso([pregunta]))

    assert await buscar.ejecutar("¿Cómo puedo cultivar tomates?") == []


async def test_ordena_por_relevancia_y_limita_los_resultados():
    respuesta = PreguntaFrecuente(1, "¿Cómo consulto?", "Por becas, escriba a Inscripciones.")
    pregunta = PreguntaFrecuente(2, "¿Hay becas?", "Consulte por correo.")
    ambas = PreguntaFrecuente(3, "¿Hay becas?", "Las becas dependen del programa.")
    buscar = BuscarPreguntasFrecuentes(InstitucionalFalso([respuesta, pregunta, ambas]))

    assert await buscar.ejecutar("becas", limite=2) == [ambas, pregunta]


async def test_consulta_vacia_conserva_el_orden_del_repositorio():
    preguntas = [PreguntaFrecuente(i, f"Pregunta {i}", "Respuesta") for i in range(4)]
    buscar = BuscarPreguntasFrecuentes(InstitucionalFalso(preguntas))

    assert await buscar.ejecutar("  ", limite=2) == preguntas[:2]


def test_palabras_clave_ignora_vacias_y_normaliza_tildes_y_plurales():
    from asistente.domain.busqueda import palabras_clave

    assert palabras_clave("¿Cómo puedo y dónde tienen los TÍTULOS de GRADO?") == {"titulo", "grado"}


def test_puntaje_clave_mide_la_fraccion_de_palabras_significativas():
    from asistente.domain.busqueda import puntaje_clave

    assert puntaje_clave("¿Puedo inscribirme sin título de grado?", "Los títulos") == 1 / 3
    assert puntaje_clave("título de grado", "Títulos de grado") == 1.0
    assert puntaje_clave("¿Cómo puedo?", "Cómo puedo inscribirme") == 0.0


async def test_una_respuesta_que_repite_las_palabras_no_compensa_una_pregunta_distinta():
    # Caso real: la respuesta de «¿Los títulos y su envío tienen costo?» habla de títulos de grado.
    costo = PreguntaFrecuente(
        1, "¿Los títulos y su envío tienen costo?",
        "El título de grado o de posgrado se emite al finalizar y su envío se abona aparte.",
    )
    buscar = BuscarPreguntasFrecuentes(InstitucionalFalso([costo]))

    assert await buscar.ejecutar("¿Puedo inscribirme sin título de grado?") == []


async def test_la_pregunta_con_la_mitad_de_las_palabras_clave_si_se_acepta():
    becas = PreguntaFrecuente(1, "¿Los planes de pago son flexibles? ¿Cuentan con becas?", "Depende del programa.")
    buscar = BuscarPreguntasFrecuentes(InstitucionalFalso([becas]))

    assert await buscar.ejecutar("hay becas?") == [becas]
    assert await buscar.ejecutar("planes de pago con becas") == [becas]


async def test_presencialidad_encuentra_la_pregunta_con_presencial_y_presenciales():
    preguntas = [
        PreguntaFrecuente(1, "¿La modalidad es presencial?", "Depende del programa."),
        PreguntaFrecuente(2, "¿Hay clases presenciales?", "Depende del programa."),
    ]
    buscar = BuscarPreguntasFrecuentes(InstitucionalFalso(preguntas))
    assert await buscar.ejecutar("consulta sobre la presencialidad") == preguntas

