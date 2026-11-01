from typing import Literal

from pydantic import BaseModel, Field

from asistente.application.tools.base import Resultado, Tool
from asistente.application.use_cases.contacto import ObtenerContacto
from asistente.domain.conversacion import DerivacionOfrecida
from asistente.domain.programas import Categoria


class DatosDeContactoTool(Tool):
    name = "datos_de_contacto"
    description = (
        "Devuelve el correo al que derivar a la persona (el del programa si existe; "
        "si no, el de Inscripciones). Úsala cuando falte información o pidan hablar "
        "con alguien."
    )

    class Input(BaseModel):
        id: int = Field(default=0, description="Id del programa (0 si no aplica).")
        categoria: Literal["oferta", "seminario", "cualquiera"] = "cualquiera"

    def __init__(self, caso_de_uso: ObtenerContacto) -> None:
        self._contacto = caso_de_uso

    async def run(self, args: Input) -> Resultado:
        categoria = None if args.categoria == "cualquiera" else Categoria(args.categoria)
        contacto = await self._contacto.ejecutar(categoria, args.id or None)
        if contacto is None:
            return Resultado({"error": "No hay un contacto configurado."})
        return Resultado(
            {"correo": contacto.correo, "es_del_programa": contacto.de_programa},
            (DerivacionOfrecida(),),
        )
