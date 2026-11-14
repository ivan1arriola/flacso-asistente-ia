from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from asistente.domain import reglas
from asistente.domain.busqueda import (
    cantidad_palabras,
    coincide_alias,
    contiene_titulo,
    puntaje,
    siglas_derivadas,
)
from asistente.domain.ports import ProgramasRepository
from asistente.domain.programas import (
    Categoria,
    Cohorte,
    Convocatoria,
    Edicion,
    Foco,
    Oferta,
    ResumenPrograma,
    Seminario,
)
from asistente.domain.reglas import EstadoInscripcion


class BuscarProgramas:
    def __init__(self, programas: ProgramasRepository) -> None:
        self._programas = programas

    async def filtrar_modalidad(self, programas: list[ResumenPrograma], modalidad: str,
                               hoy: date) -> list[ResumenPrograma]:
        from asistente.domain.comentarios import normalizar

        equivalentes = {'virtual': {'virtual', 'en linea', 'online', 'a distancia'},
                        'presencial': {'presencial'}}
        claves = {(c.categoria, c.programa_id) for c in await self._programas.convocatorias()
                  if c.publicada and c.estado not in {'cancelada', 'finalizada'}
                  and (c.fecha_fin is None or c.fecha_fin >= hoy)
                  and normalizar(c.modalidad) in equivalentes[modalidad]}
        return [p for p in programas if (p.categoria, p.id) in claves]

    async def ejecutar(
        self,
        consulta: str,
        categoria: Categoria | None = None,
        tipo: str | None = None,
    ) -> list[ResumenPrograma]:
        todos = await self._programas.listar()
        if categoria is not None:
            todos = [p for p in todos if p.categoria is categoria]
        if tipo is not None:
            todos = [p for p in todos if p.tipo == tipo]
        if not consulta.strip():
            return todos
        # 1. Si trae un título completo, es ese programa (no los que lo mencionan de pasada).
        exactos = [p for p in todos if contiene_titulo(consulta, p.nombre)]
        if exactos:
            max_palabras = max(cantidad_palabras(p.nombre) for p in exactos)
            return [p for p in exactos if cantidad_palabras(p.nombre) == max_palabras]
        # 2. Abreviación oficial del programa (prioridad sobre alias y siglas derivadas).
        por_abreviacion = [
            p
            for p in todos
            if p.abreviacion and coincide_alias(consulta, p.abreviacion, p.nombre, p.tipo)
        ]
        if por_abreviacion:
            return por_abreviacion
        # 3. Alias verificados explícitos en el resumen del catálogo.
        por_alias = [
            p
            for p in todos
            if any(coincide_alias(consulta, a, p.nombre, p.tipo) for a in p.alias)
        ]
        if por_alias:
            return por_alias
        # 4. Deben estar todas las palabras: «maestría género» no devuelve «diploma».
        por_palabras = [p for p in todos if puntaje(consulta, f"{p.nombre} {p.tipo}") == 1.0]
        if por_palabras:
            return por_palabras
        # 5. Siglas derivadas con reglas explícitas (si coincide más de una propuesta, devuelve todas).
        return [
            p
            for p in todos
            if any(
                coincide_alias(consulta, sigla, p.nombre, p.tipo)
                for sigla in siglas_derivadas(p.nombre)
            )
        ]


class BuscarConvocatorias:
    """Cohortes y ediciones que empiezan en un período, con su programa."""

    _NO_VIGENTES = {"cancelada", "finalizada"}

    def __init__(self, programas: ProgramasRepository, hoy: Callable[[], date]) -> None:
        self._programas = programas
        self._hoy = hoy

    async def ejecutar(
        self,
        desde: date | None = None,
        hasta: date | None = None,
        categoria: Categoria | None = None,
        tipo: str | None = None,
    ) -> list[tuple[ResumenPrograma, Convocatoria]]:
        desde = desde or self._hoy()
        catalogo = {(p.categoria, p.id): p for p in await self._programas.listar()}
        encontradas = []
        for c in await self._programas.convocatorias():
            programa = catalogo.get((c.categoria, c.programa_id))
            if (
                programa is None  # no está publicado en el catálogo
                or not c.publicada
                or c.estado in self._NO_VIGENTES
                or c.fecha_inicio is None
                or c.fecha_inicio < desde
                or (hasta is not None and c.fecha_inicio > hasta)
                or (categoria is not None and c.categoria is not categoria)
                or (tipo is not None and programa.tipo != tipo)
            ):
                continue
            encontradas.append((programa, c))
        encontradas.sort(key=lambda par: (par[1].fecha_inicio, par[0].nombre))
        return encontradas


@dataclass(frozen=True)
class FichaPrograma:
    programa: Oferta | Seminario
    inscripcion: EstadoInscripcion
    convocatoria: Cohorte | Edicion | None

    @property
    def foco(self) -> Foco:
        p = self.programa
        categoria = Categoria.OFERTA if isinstance(p, Oferta) else Categoria.SEMINARIO
        return Foco(categoria, p.id, p.nombre, p.url, self.inscripcion is EstadoInscripcion.ABIERTA)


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


@dataclass(frozen=True)
class Resolucion:
    """A qué programa se refiere un texto: uno, varios o ninguno."""

    estado: Literal["unico", "varios", "varios_tipos", "ninguno"]
    programas: tuple[ResumenPrograma, ...] = ()
    cantidad_por_tipo: dict[str, int] = field(default_factory=dict)


class ResolverPrograma:
    """Traduce lo que escribió la persona a un programa del catálogo, sin elegir por aproximación.

    Si no dijo el tipo y hay propuestas de más de uno, no decide: lo devuelve para preguntar.
    """

    def __init__(self, buscar: BuscarProgramas) -> None:
        self._buscar = buscar

    async def ejecutar(self, consulta: str, tipo: str | None = None) -> Resolucion:
        encontrados = await self._buscar.ejecutar(consulta, None, tipo)
        conteo: dict[str, int] = {}
        for p in encontrados:
            conteo[p.tipo] = conteo.get(p.tipo, 0) + 1
        if tipo is None and len(conteo) > 1:
            return Resolucion("varios_tipos", tuple(encontrados), conteo)
        if not encontrados:
            return Resolucion("ninguno")
        if len(encontrados) == 1:
            return Resolucion("unico", tuple(encontrados), conteo)
        return Resolucion("varios", tuple(encontrados), conteo)
