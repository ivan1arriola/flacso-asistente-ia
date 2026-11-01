from asistente.domain.busqueda import puntaje
from asistente.domain.institucional import Convenio, PreguntaFrecuente
from asistente.domain.ports import InstitucionalRepository


class BuscarPreguntasFrecuentes:
    def __init__(self, institucional: InstitucionalRepository) -> None:
        self._institucional = institucional

    async def ejecutar(self, consulta: str, limite: int = 3) -> list[PreguntaFrecuente]:
        preguntas = await self._institucional.preguntas_frecuentes()
        if not consulta.strip():
            return preguntas[:limite]
        # La pregunta pesa más que la respuesta.
        puntuadas = [
            (2 * puntaje(consulta, p.pregunta) + puntaje(consulta, p.respuesta), p)
            for p in preguntas
        ]
        ordenadas = sorted((x for x in puntuadas if x[0] > 0), key=lambda x: -x[0])
        return [p for _, p in ordenadas[:limite]]


class ListarConvenios:
    def __init__(self, institucional: InstitucionalRepository) -> None:
        self._institucional = institucional

    async def ejecutar(self) -> list[Convenio]:
        return await self._institucional.convenios()
