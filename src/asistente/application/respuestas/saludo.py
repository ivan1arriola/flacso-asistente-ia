"""Saludo y los casos en que no hay una respuesta del catálogo que corresponda."""

from typing import Literal

from pydantic import BaseModel, Field

from asistente.application.respuestas import vistas
from asistente.application.respuestas.base import Contexto, Plantilla, Salida, TipoRespuesta

_TEXTOS = {
    "saludo": "Hola. ¿En qué podemos ayudarle?",
    "agradecimiento": "Gracias por escribirnos. Si necesita algo más, estamos a su disposición.",
    "despedida": "Hasta luego. Quedamos a su disposición para lo que necesite.",
}


class PlantillaSaludo(Plantilla):
    name = "saludo"
    respuesta = TipoRespuesta.FIJA
    description = "Saludo, agradecimiento o despedida, sin ninguna consulta."

    class Params(BaseModel):
        tipo: Literal["saludo", "agradecimiento", "despedida"] = Field(default="saludo")

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        menu = vistas.MENU_INICIAL if params.tipo == "saludo" and ctx.primer_contacto else ()
        return Salida(_TEXTOS[params.tipo], menu)


class PlantillaFueraDeAlcance(Plantilla):
    name = "fuera_de_alcance"
    respuesta = TipoRespuesta.FIJA
    description = (
        "Nada del resto corresponde: otro tema que no es de FLACSO Uruguay, o un pedido que "
        "el asistente no puede atender."
    )

    class Params(BaseModel):
        pass

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        return Salida(vistas.TEXTO_FUERA_DE_ALCANCE, vistas.MENU_INICIAL)


NO_ENTENDI = Salida(vistas.TEXTO_NO_ENTENDI, vistas.MENU_INICIAL)
SIN_FUENTE = Salida(vistas.TEXTO_SIN_FUENTE)
FALLO = Salida(vistas.TEXTO_FALLO)
