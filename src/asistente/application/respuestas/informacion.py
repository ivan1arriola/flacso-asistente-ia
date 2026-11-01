"""Pedir más información de un programa (fechas, precios, etc.): inicia el proceso (ver `proceso_informacion.py`)."""

from typing import Literal

from pydantic import BaseModel, Field

from asistente.application.proceso_informacion import ProcesoInformacionFlow
from asistente.application.respuestas.base import Contexto, Plantilla, Salida
from asistente.application.respuestas.parametros import AYUDA_PROGRAMA, AYUDA_TIPO, Tipo
from asistente.domain.consulta_informacion import NIVELES


class PlantillaPedirInformacion(Plantilla):
    name = "pedir_informacion"
    description = (
        "La persona pide que le envíen más información de un programa por correo (fechas, precios, "
        "etc.), o pregunta por precios, costos, aranceles, cuotas, matrícula o «cuánto sale». "
        "Los precios no se dicen en el chat: se envían por correo. Para ver los datos del "
        "programa en el chat (requisitos, modalidad, fechas), usar ficha_programa."
    )

    class Params(BaseModel):
        programa: str = Field(default="", description=AYUDA_PROGRAMA)
        tipo: Tipo = Field(default="cualquiera", description=AYUDA_TIPO)
        # Solo si la persona ya los escribió en ESTE mensaje; vacío si no.
        nombre: str = Field(default="", description="Nombre, si ya lo dijo en este mensaje.")
        apellido: str = Field(default="", description="Apellido, si ya lo dijo en este mensaje.")
        correo: str = Field(default="", description="Correo electrónico, si ya lo dijo en este mensaje.")
        pais: str = Field(default="", description="País de residencia, si ya lo dijo en este mensaje.")
        profesion: str = Field(default="", description="Profesión, si ya la dijo en este mensaje.")
        nivel_academico: Literal["", *NIVELES] = Field(
            default="", description="Nivel académico, solo si ya lo dijo en este mensaje."
        )

    def __init__(self, flujo: ProcesoInformacionFlow) -> None:
        self._flujo = flujo

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        datos = params.model_dump(exclude={"programa", "tipo"})
        return await self._flujo.iniciar(ctx, params.programa, params.tipo, datos)
