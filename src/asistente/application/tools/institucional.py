from pydantic import BaseModel, Field

from asistente.application.tools.base import Resultado, Tool
from asistente.application.use_cases.institucional import (
    BuscarPreguntasFrecuentes,
    ListarConvenios,
)


class PreguntasFrecuentesTool(Tool):
    name = "buscar_preguntas_frecuentes"
    description = (
        "Busca en las preguntas frecuentes oficiales (trámites, becas, certificados, "
        "plataforma, etc.). Úsala antes de responder dudas generales de la institución."
    )

    class Input(BaseModel):
        consulta: str = Field(description="La duda de la persona, en pocas palabras.")

    def __init__(self, caso_de_uso: BuscarPreguntasFrecuentes) -> None:
        self._buscar = caso_de_uso

    async def run(self, args: Input) -> Resultado:
        encontradas = await self._buscar.ejecutar(args.consulta)
        return Resultado(
            {
                "total": len(encontradas),
                "preguntas": [{"pregunta": p.pregunta, "respuesta": p.respuesta} for p in encontradas],
            }
        )


class ConveniosTool(Tool):
    name = "listar_convenios"
    description = "Lista los convenios institucionales vigentes de FLACSO Uruguay."

    class Input(BaseModel):
        pass

    def __init__(self, caso_de_uso: ListarConvenios) -> None:
        self._listar = caso_de_uso

    async def run(self, args: Input) -> Resultado:
        convenios = await self._listar.ejecutar()
        return Resultado(
            {
                "total": len(convenios),
                "convenios": [
                    {"nombre": c.nombre, "descripcion": c.descripcion or None, "enlace": c.url or None}
                    for c in convenios
                ],
            }
        )
