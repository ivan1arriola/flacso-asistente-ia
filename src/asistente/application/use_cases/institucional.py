from asistente.domain.busqueda import puntaje_clave
from asistente.domain.institucional import Convenio, PreguntaFrecuente
from asistente.domain.ports import InstitucionalRepository


class BuscarPreguntasFrecuentes:
    # La pregunta publicada debe contener al menos la mitad de las palabras clave de la consulta.
    # Una respuesta larga que repite esas palabras no alcanza: «¿Puedo inscribirme sin título de
    # grado?» no es «¿Los títulos y su envío tienen costo?» aunque su respuesta mencione el grado.
    MINIMO_EN_PREGUNTA = 0.5

    def __init__(self, institucional: InstitucionalRepository) -> None:
        self._institucional = institucional

    async def ejecutar(self, consulta: str, limite: int = 3) -> list[PreguntaFrecuente]:
        preguntas = await self._institucional.preguntas_frecuentes()
        if not consulta.strip():
            return preguntas[:limite]
        candidatas = []
        for p in preguntas:
            en_pregunta = puntaje_clave(consulta, p.pregunta)
            if en_pregunta >= self.MINIMO_EN_PREGUNTA:
                # La pregunta pesa más que la respuesta.
                candidatas.append((2 * en_pregunta + puntaje_clave(consulta, p.respuesta), p))
        candidatas.sort(key=lambda x: -x[0])
        return [p for _, p in candidatas[:limite]]


class ListarConvenios:
    def __init__(self, institucional: InstitucionalRepository) -> None:
        self._institucional = institucional

    async def ejecutar(self) -> list[Convenio]:
        return await self._institucional.convenios()
