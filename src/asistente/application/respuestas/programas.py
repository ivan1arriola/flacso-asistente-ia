"""Respuestas sobre posgrados y seminarios: buscar, qué empieza cuándo y la ficha."""

from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from asistente.application.respuesta import Opcion
from asistente.application.respuestas import vistas
from asistente.application.respuestas.base import Contexto, Plantilla, Salida
from asistente.application.respuestas.parametros import (
    AYUDA_PROGRAMA,
    AYUDA_TIPO,
    Tipo,
    a_tipo,
)
from asistente.application.use_cases.programas import (
    BuscarConvocatorias,
    BuscarProgramas,
    ObtenerPrograma,
    ResolverPrograma,
)
from asistente.domain.conversacion import BusquedaRealizada, ProgramaConsultado
from asistente.domain.programas import ResumenPrograma


def _conteo(programas: list[ResumenPrograma]) -> dict[str, int]:
    conteo: dict[str, int] = {}
    for p in programas:
        conteo[p.tipo] = conteo.get(p.tipo, 0) + 1
    return conteo


class PlantillaBuscarProgramas(Plantilla):
    name = "buscar_programas"
    description = (
        "La persona quiere explorar qué hay: por tema («algo de género»), sigla o por tipo "
        "(«qué maestrías tienen»). Muestra una lista para elegir."
    )

    class Params(BaseModel):
        consulta: str = Field(
            default="",
            description="Tema, sigla o palabras del nombre. Vacío si solo pide un tipo.",
        )
        tipo: Tipo = Field(default="cualquiera", description=AYUDA_TIPO)
        modalidad: Literal['cualquiera', 'virtual', 'presencial'] = Field(
            default='cualquiera', description='Modalidad pedida; no es un tema de búsqueda.'
        )

    def __init__(self, buscar: BuscarProgramas) -> None:
        self._buscar = buscar

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        encontrados = await self._buscar.ejecutar(params.consulta, None, a_tipo(params.tipo))
        if params.modalidad != 'cualquiera':
            encontrados = await self._buscar.filtrar_modalidad(encontrados, params.modalidad, ctx.hoy)
            if not encontrados:
                return Salida('No encontré propuestas con esa modalidad en las convocatorias publicadas. '
                              'Podés consultar al equipo en inscripciones@flacso.edu.uy.')
        conteo = _conteo(encontrados)
        if params.tipo == "cualquiera" and len(conteo) > 1:
            return vistas.preguntar_tipo(conteo, acotada=bool(params.consulta.strip()))
        if not encontrados:
            return vistas.sin_coincidencias(params.consulta)
        intro = vistas.intro_de_lista(encontrados, params.consulta)
        if params.modalidad != 'cualquiera':
            intro = f'Encontré estas propuestas con modalidad {params.modalidad} en sus convocatorias publicadas. Elegí una opción para ver su información:'
        return vistas.lista_de_programas(encontrados, intro)


class PlantillaProximasConvocatorias(Plantilla):
    name = "proximas_convocatorias"
    description = (
        "La persona pregunta qué abre, empieza o se dicta en una fecha o período («qué abre en "
        "noviembre», «qué empieza pronto»). Lista lo que empieza en ese rango."
    )

    class Params(BaseModel):
        desde: str = Field(default="", description="Primer día del período, AAAA-MM-DD. Vacío = desde hoy.")
        hasta: str = Field(default="", description="Último día del período, AAAA-MM-DD. Vacío = sin tope.")
        tipo: Tipo = Field(default="cualquiera", description=AYUDA_TIPO)

    def __init__(self, buscar: BuscarConvocatorias) -> None:
        self._buscar = buscar

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        try:
            desde = date.fromisoformat(params.desde) if params.desde else None
            hasta = date.fromisoformat(params.hasta) if params.hasta else None
        except ValueError:
            return Salida("No pudimos interpretar las fechas. Indíquenos el mes o el período que le interesa.")
        reciente = hasta is None and (desde is None or desde == ctx.hoy)
        limite_inferior = ctx.hoy - timedelta(days=7) if reciente else desde
        encontradas = await self._buscar.ejecutar(limite_inferior, hasta, None, a_tipo(params.tipo))
        conteo = _conteo([p for p, _ in encontradas])

        # «Desde hoy» es solo el límite de la búsqueda: escribir la fecha suena a que empiezan hoy.
        if desde == ctx.hoy and hasta is None:
            desde = None
        periodo = (
            f"entre el {vistas.fecha(desde)} y el {vistas.fecha(hasta)}" if desde and hasta
            else f"desde el {vistas.fecha(desde)}" if desde
            else f"hasta el {vistas.fecha(hasta)}" if hasta
            else "próximamente"
        )
        if not encontradas:
            return Salida(
                f"No hay propuestas con inicio previsto {periodo}.", (), (BusquedaRealizada(0),)
            )
        tipo = next(iter(conteo)) if len(conteo) == 1 else None
        nota = f" Mostramos las primeras {vistas.MAX_LISTA}." if len(encontradas) > vistas.MAX_LISTA else ""
        opciones = tuple(
            Opcion(
                p.nombre,
                vistas.ver_info(p.nombre),
                detalle=(f"Comenzó el {vistas.fecha(c.fecha_inicio)}" if reciente and c.fecha_inicio < ctx.hoy
                         else f"Empieza el {vistas.fecha(c.fecha_inicio)}"),
            )
            for p, c in encontradas[: vistas.MAX_LISTA]
        )
        encabezado = ("Propuestas recientemente comenzadas y próximas a empezar"
                      if reciente and any(c.fecha_inicio < ctx.hoy for _, c in encontradas)
                      else f"{vistas.plural(tipo).capitalize() if tipo else 'Propuestas'} que comienzan {periodo}")
        return Salida(
            f"{encabezado}. "
            f"Elija una opción para ver su información:{nota}",
            opciones,
            (BusquedaRealizada(len(encontradas)),),
        )


class PlantillaElegirPrograma(Plantilla):
    """La publicación presenta varias propuestas: se ofrecen para que la persona elija una."""

    name = "elegir_programa"
    description = "Solo para comentarios: lista las propuestas de una publicación."
    para_ia = False

    class Params(BaseModel):
        programas: list[str] = Field(min_length=2, max_length=10, description="Títulos de las propuestas.")

    def __init__(self, resolver: ResolverPrograma) -> None:
        self._resolver = resolver

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        elegidos: list[ResumenPrograma] = []
        for nombre in params.programas:
            resolucion = await self._resolver.ejecutar(nombre, None)
            if resolucion.estado == "unico":
                candidato = resolucion.programas[0]
            else:  # varios tipos o varios resultados: solo vale el título exacto
                candidato = next(
                    (p for p in resolucion.programas if p.nombre.casefold() == nombre.strip().casefold()), None
                )
            if candidato is not None and all(candidato.id != e.id or candidato.categoria != e.categoria for e in elegidos):
                elegidos.append(candidato)
        if not elegidos:
            return Salida(vistas.TEXTO_COMENTARIO_ACLARAR, vistas.MENU_INICIAL)
        opciones = tuple(
            Opcion(p.nombre, vistas.ver_info(p.nombre), detalle=vistas.singular(p.tipo)) for p in elegidos
        )
        return Salida(vistas.TEXTO_ELEGIR_PROGRAMA, opciones, (BusquedaRealizada(len(opciones)),))


Aspecto = Literal[
    "general", "requisitos", "modalidad", "fechas", "inscripcion", "duracion", "reconocimiento"
]


class PlantillaFichaPrograma(Plantilla):
    name = "ficha_programa"
    description = (
        "La persona quiere información de UN programa concreto (nombre, sigla o «ese programa»): "
        "requisitos, modalidad, fechas, inscripción, duración, reconocimiento, o un resumen."
    )

    class Params(BaseModel):
        programa: str = Field(default="", description=AYUDA_PROGRAMA)
        tipo: Tipo = Field(default="cualquiera", description=AYUDA_TIPO)
        aspecto: Aspecto = Field(
            default="general",
            description="Qué quiere saber: general (resumen) o uno de los puntos si lo pidió.",
        )

    def __init__(
        self, resolver: ResolverPrograma, obtener: ObtenerPrograma, correo_general: str
    ) -> None:
        self._resolver = resolver
        self._obtener = obtener
        self._correo = correo_general

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        foco = ctx.estado.foco
        if params.programa.strip():
            resolucion = await self._resolver.ejecutar(params.programa, a_tipo(params.tipo))
            if resolucion.estado != "unico":
                return vistas.salida_de_resolucion(resolucion, params.programa)
            elegido = resolucion.programas[0]
            categoria, id = elegido.categoria, elegido.id
        elif foco is not None:
            categoria, id = foco.categoria, foco.id
        else:
            return Salida("¿De qué programa desea información? Indíquenos el nombre o el tema.")

        ficha = await self._obtener.ejecutar(categoria, id)
        if ficha is None:
            return Salida("No encontramos ese programa publicado. Indíquenos otro nombre o tema.")
        return Salida(
            vistas.ficha(ficha, params.aspecto, self._correo),
            vistas.opciones_de_ficha(ficha),
            (ProgramaConsultado(ficha.foco),),
        )
