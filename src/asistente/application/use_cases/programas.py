from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from asistente.domain import reglas
from asistente.domain.busqueda import (
    cantidad_palabras,
    coincide_alias,
    contiene_titulo,
    palabras_aproximadas,
    palabras_clave,
    siglas_derivadas,
)
from asistente.domain.ports import ProgramasRepository
from asistente.domain.programas import (
    TIPOS,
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

PALABRAS_DE_CATALOGO = palabras_clave(
    "posgrados cursos programas propuestas ofertas académicas académicos disponibles "
    "ver mostrar listar conocer catálogo lista"
)


@dataclass(frozen=True)
class Coincidencias:
    programas: tuple[ResumenPrograma, ...] = ()
    aproximadas: bool = False
    parciales: tuple[ResumenPrograma, ...] = ()


class BuscarProgramas:
    def __init__(self, programas: ProgramasRepository) -> None:
        self._programas = programas

    async def filtrar_modalidad(self, programas: list[ResumenPrograma], modalidad: str,
                               hoy: date) -> list[ResumenPrograma]:
        from asistente.domain.comentarios import normalizar

        equivalentes = {'virtual': {'virtual', 'virtual con encuentros sincronicos',
                                    'en linea', 'online', 'a distancia'},
                        'presencial': {'presencial'}}
        claves = {(c.categoria, c.programa_id) for c in await self._programas.convocatorias()
                  if c.publicada and c.estado not in {'cancelada', 'finalizada'}
                  and (c.fecha_fin is None or c.fecha_fin >= hoy)
                  and normalizar(c.modalidad) in equivalentes[modalidad]}
        return [p for p in programas if (p.categoria, p.id) in claves]

    async def con_inscripcion_abierta(self, programas: list[ResumenPrograma], hoy: date) -> list[ResumenPrograma]:
        """Los que tienen una convocatoria publicada, vigente y con la preinscripción abierta."""
        claves = {(c.categoria, c.programa_id) for c in await self._programas.convocatorias()
                  if c.publicada and c.preinscripcion_abierta and c.estado not in {'cancelada', 'finalizada'}
                  and (c.fecha_fin is None or c.fecha_fin >= hoy)}
        return [p for p in programas if (p.categoria, p.id) in claves]

    async def ejecutar(
        self,
        consulta: str,
        categoria: Categoria | None = None,
        tipo: str | None = None,
    ) -> list[ResumenPrograma]:
        return list((await self.coincidencias(consulta, categoria, tipo)).programas)

    async def coincidencias(
        self,
        consulta: str,
        categoria: Categoria | None = None,
        tipo: str | None = None,
        *,
        aproximar: bool = True,
    ) -> Coincidencias:
        todos = await self._programas.listar()
        if categoria is not None:
            todos = [p for p in todos if p.categoria is categoria]
        del_tipo = todos if tipo is None else [p for p in todos if p.tipo == tipo]
        estrictos = self._buscar_en(consulta, del_tipo)
        if estrictos or not consulta.strip() or not aproximar:
            return Coincidencias(tuple(estrictos))
        if tipo is not None:
            sin_tipo = self._buscar_en(consulta, todos)
            if sin_tipo:
                return Coincidencias(tuple(sin_tipo[:3]), aproximadas=True)
        return self._aproximar(consulta, todos)

    @staticmethod
    def _buscar_en(consulta: str, todos: list[ResumenPrograma]) -> list[ResumenPrograma]:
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
        # 4. Deben estar todas las palabras clave, incluido el tipo si se escribió.
        buscadas = palabras_clave(consulta) - PALABRAS_DE_CATALOGO
        if buscadas:
            por_palabras = [p for p in todos if buscadas <= palabras_clave(f"{p.nombre} {p.tipo}")]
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

    @staticmethod
    def _aproximar(consulta: str, todos: list[ResumenPrograma]) -> Coincidencias:
        buscadas = palabras_aproximadas(consulta) - PALABRAS_DE_CATALOGO
        ranking = []
        for programa in todos:
            comunes = buscadas & palabras_aproximadas(f"{programa.nombre} {programa.tipo}")
            tema = comunes - TIPOS.keys()
            if tema:
                fuerza = (len(tema), len(comunes))
                suficiente = len(comunes) >= 2 or any(p.isalpha() and len(p) >= 6 for p in tema)
                ranking.append((fuerza, suficiente, programa))
        ranking.sort(key=lambda fila: fila[0], reverse=True)
        fuertes = [(fuerza, p) for fuerza, suficiente, p in ranking if suficiente]
        if fuertes:
            mejor = fuertes[0][0]
            empatados = tuple(p for fuerza, p in fuertes if fuerza == mejor)
            return Coincidencias(empatados[:3], aproximadas=True)
        return Coincidencias(parciales=tuple(p for _, _, p in ranking[:3]))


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
    aproximadas: bool = False
    parciales: tuple[ResumenPrograma, ...] = ()


class ResolverPrograma:
    """Identifica un programa del catálogo o devuelve las opciones para aclarar la consulta."""

    def __init__(self, buscar: BuscarProgramas) -> None:
        self._buscar = buscar

    async def ejecutar(
        self, consulta: str, tipo: str | None = None, *, aproximar: bool = True
    ) -> Resolucion:
        resultado = await self._buscar.coincidencias(consulta, tipo=tipo, aproximar=aproximar)
        encontrados = resultado.programas
        conteo: dict[str, int] = {}
        for p in encontrados:
            conteo[p.tipo] = conteo.get(p.tipo, 0) + 1
        if tipo is None and len(conteo) > 1 and not resultado.aproximadas:
            return Resolucion("varios_tipos", encontrados, conteo)
        if not encontrados:
            return Resolucion("ninguno", parciales=resultado.parciales)
        if len(encontrados) == 1 and not resultado.aproximadas:
            return Resolucion("unico", encontrados, conteo)
        return Resolucion("varios", encontrados, conteo, aproximadas=resultado.aproximadas)
