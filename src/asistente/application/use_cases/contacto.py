from dataclasses import dataclass

from asistente.domain.ports import ProgramasRepository
from asistente.domain.programas import Categoria


@dataclass(frozen=True)
class Contacto:
    correo: str
    de_programa: bool  # True si es el correo propio del programa


class ObtenerContacto:
    def __init__(self, programas: ProgramasRepository, correo_general: str) -> None:
        self._programas = programas
        self._correo_general = correo_general

    async def ejecutar(self, categoria: Categoria | None, id: int | None) -> Contacto | None:
        if categoria is not None and id:
            programa = (
                await self._programas.obtener_oferta(id)
                if categoria is Categoria.OFERTA
                else await self._programas.obtener_seminario(id)
            )
            if programa is not None and programa.correo:
                return Contacto(programa.correo, de_programa=True)
        if self._correo_general:
            return Contacto(self._correo_general, de_programa=False)
        return None
