from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from asistente.domain import reglas
from asistente.domain.busqueda import puntaje
from asistente.domain.ports import ProgramasRepository
from asistente.domain.programas import (
    Categoria,
    Cohorte,
    Edicion,
    Oferta,
    ResumenPrograma,
    Seminario,
)
from asistente.domain.reglas import EstadoInscripcion


class BuscarProgramas:
    def __init__(self, programas: ProgramasRepository) -> None:
        self._programas = programas

    async def ejecutar(
        self, consulta: str, categoria: Categoria | None = None, limite: int = 10
    ) -> list[ResumenPrograma]:
        todos = await self._programas.listar()
        if categoria is not None:
            todos = [p for p in todos if p.categoria is categoria]
        if not consulta.strip():
            return todos[:limite]
        # Deben estar todas las palabras: «maestría género» no devuelve «diploma».
        return [p for p in todos if puntaje(consulta, f"{p.nombre} {p.tipo}") == 1.0][:limite]


@dataclass(frozen=True)
class FichaPrograma:
    programa: Oferta | Seminario
    inscripcion: EstadoInscripcion
    convocatoria: Cohorte | Edicion | None


class ObtenerPrograma:
    def __init__(self, programas: ProgramasRepository, hoy: Callable[[], date]) -> None:
        self._programas = programas
        self._hoy = hoy

    async def ejecutar(self, categoria: Categoria, id: int) -> FichaPrograma | None:
        if categoria is Categoria.OFERTA:
            oferta = await self._programas.obtener_oferta(id)
            if oferta is None:
                return None
            estado, cohorte = reglas.inscripcion_de_oferta(oferta)
            return FichaPrograma(oferta, estado, cohorte)

        seminario = await self._programas.obtener_seminario(id)
        if seminario is None:
            return None
        estado, edicion = reglas.inscripcion_de_seminario(seminario, self._hoy())
        return FichaPrograma(seminario, estado, edicion)
