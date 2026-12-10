"""Pedir más información de un posgrado (la carta, con fechas y precios): inicia el proceso (ver `proceso_informacion.py`)."""

from pydantic import BaseModel, Field

from asistente.application.proceso_informacion import ProcesoInformacionFlow
from asistente.application.respuestas.base import Contexto, Plantilla, Salida, TipoRespuesta
from asistente.application.respuestas.parametros import Tipo


class PlantillaPedirInformacion(Plantilla):
    name = "pedir_informacion"
    respuesta = TipoRespuesta.FIJA
    description = (
        "La persona pide que le envíen más información de un programa por correo (fechas, precios, "
        "etc.), o pregunta por precios, costos, aranceles, cuotas, matrícula o «cuánto sale». "
        "Los precios no se dicen en el chat: están en la carta del posgrado, que se envía por "
        "correo al completar el pedido. Para ver los datos del "
        "programa en el chat (requisitos, modalidad, fechas), usar ficha_programa."
    )

    class Params(BaseModel):
        programa: str = ""
        tipo: Tipo = "cualquiera"
        # Solo si la persona ya los escribió en ESTE mensaje; vacío si no.
        nombre: str = Field(default="", description="Nombre, si ya lo dijo en este mensaje.")
        apellido: str = Field(default="", description="Apellido, si ya lo dijo en este mensaje.")
        correo: str = Field(default="", description="Correo electrónico, si ya lo dijo en este mensaje.")

    def __init__(self, flujo: ProcesoInformacionFlow) -> None:
        self._flujo = flujo

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        datos = params.model_dump(exclude={"programa", "tipo"})
        return await self._flujo.iniciar(ctx, params.programa, params.tipo, datos)
