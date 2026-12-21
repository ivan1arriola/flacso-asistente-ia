"""Respuestas sobre posgrados y seminarios: buscar, qué empieza cuándo y la ficha."""

from dataclasses import replace
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from asistente.application.respuesta import Opcion
from asistente.application.respuestas import vistas
from asistente.application.respuestas.base import Contexto, Plantilla, Salida, TipoRespuesta
from asistente.application.respuestas.parametros import Tipo, a_tipo
from asistente.application.use_cases.programas import (
    PALABRAS_DE_CATALOGO,
    BuscarConvocatorias,
    BuscarProgramas,
    ObtenerPrograma,
    ResolverPrograma,
)
from asistente.domain.busqueda import PALABRAS_DE_NIVEL, nivel_no_ofrecido, palabras_clave
from asistente.domain.conversacion import BusquedaRealizada, ProgramaConsultado
from asistente.domain.programas import Categoria, ResumenPrograma


def _conteo(programas: list[ResumenPrograma]) -> dict[str, int]:
    conteo: dict[str, int] = {}
    for p in programas:
        conteo[p.tipo] = conteo.get(p.tipo, 0) + 1
    return conteo


class PlantillaBuscarProgramas(Plantilla):
    name = "buscar_programas"
    respuesta = TipoRespuesta.SELECCION
    description = (
        "Busca propuestas por tema («algo de género»), sigla, tipo o modalidad "
        "(«qué maestrías virtuales tienen»)."
    )

    class Params(BaseModel):
        consulta: str = Field(
            default="",
            description=(
                "Tema, sigla o palabras del nombre. Vacío para el catálogo general o si solo pide un tipo. "
                "Si pide licenciaturas, carreras de grado o doctorados, incluí esa palabra."
            ),
        )
        tipo: Tipo = "cualquiera"
        modalidad: Literal['cualquiera', 'virtual', 'presencial'] = Field(
            default='cualquiera', description='Modalidad pedida; no es un tema de búsqueda.'
        )
        solo_cerradas: bool = Field(
            default=False, description="Solo si pide ver los seminarios con la inscripción cerrada.",
        )

    def __init__(self, buscar: BuscarProgramas, correo: str) -> None:
        self._buscar = buscar
        self._correo = correo

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        if params.tipo != "seminario" and (nivel := nivel_no_ofrecido(params.consulta)):
            return vistas.nivel_no_ofrecido(nivel, await self._relacionados(params.consulta))
        consulta = params.consulta if palabras_clave(params.consulta) - PALABRAS_DE_CATALOGO else ""
        tipo = a_tipo(params.tipo)
        resultado = await self._buscar.coincidencias(consulta, tipo=tipo)
        encontrados = list(resultado.programas)
        parciales = resultado.parciales
        if params.modalidad != 'cualquiera':
            if encontrados:
                encontrados = await self._buscar.filtrar_modalidad(encontrados, params.modalidad, ctx.hoy)
            elif parciales:
                parciales = tuple(await self._buscar.filtrar_modalidad(list(parciales), params.modalidad, ctx.hoy))
        if not encontrados:
            return vistas.sin_coincidencias(
                consulta, parciales, self._correo,
                modalidad=None if params.modalidad == "cualquiera" else params.modalidad,
            )
        if resultado.aproximadas:
            otro_tipo = tipo is not None and any(p.tipo != tipo for p in encontrados)
            return vistas.aclarar_programa(tuple(encontrados), otro_tipo=otro_tipo)
        conteo = _conteo(encontrados)
        if params.tipo == "cualquiera" and len(conteo) > 1:
            return vistas.preguntar_tipo(
                conteo, bool(consulta.strip()), self.name,
                {"consulta": consulta, "modalidad": params.modalidad},
                abiertos=await self._seminarios_abiertos(encontrados, ctx),
            )
        if all(p.categoria is Categoria.SEMINARIO for p in encontrados):
            if (separados := await self._seminarios(encontrados, params, consulta, ctx)) is not None:
                return separados
        intro = vistas.intro_de_lista(encontrados, consulta)
        if params.modalidad != "cualquiera":
            intro = vistas.intro_de_modalidad(params.modalidad)
        return vistas.lista_de_programas(encontrados, intro)

    async def _relacionados(self, consulta: str) -> tuple[ResumenPrograma, ...]:
        """Posgrados (sin seminarios) del tema que acompaña al nivel: «doctorado en educación» → educación."""
        tema = palabras_clave(consulta) - PALABRAS_DE_CATALOGO - PALABRAS_DE_NIVEL
        if not tema:
            return ()
        resultado = await self._buscar.coincidencias(" ".join(sorted(tema)))
        return tuple(p for p in resultado.programas if p.categoria is not Categoria.SEMINARIO)

    async def _seminarios_abiertos(self, programas: list[ResumenPrograma], ctx: Contexto) -> dict[str, int]:
        """Cuántos seminarios tienen la inscripción abierta, para el botón; vacío si no hay o no se puede saber."""
        seminarios = [p for p in programas if p.categoria is Categoria.SEMINARIO]
        if not seminarios:
            return {}
        try:
            return {"seminario": len(await self._buscar.con_inscripcion_abierta(seminarios, ctx.hoy))}
        except Exception:
            return {}

    async def _seminarios(self, seminarios: list[ResumenPrograma], params: Params, consulta: str,
                          ctx: Contexto) -> Salida | None:
        """Los seminarios son muchos y casi todos cerrados: primero los abiertos, los cerrados detrás de un botón.

        None = mostrar la lista tal cual (todos abiertos, o no se pudo saber cuáles lo están)."""
        try:
            abiertos = await self._buscar.con_inscripcion_abierta(seminarios, ctx.hoy)
        except Exception:
            return None
        cerrados = [p for p in seminarios if p not in abiertos]
        if not cerrados:
            return None
        sobre = f" sobre «{consulta.strip()}»" if consulta.strip() else ""
        if params.solo_cerradas:
            n = len(cerrados)
            return vistas.lista_de_programas(cerrados, (
                f"{'Este seminario' if n == 1 else f'Estos {n} seminarios'}{sobre} "
                f"{'tiene' if n == 1 else 'tienen'} la inscripción cerrada por ahora. "
                "Elija una opción para ver su información:"
            ))
        ver_cerrados = Opcion(
            f"Con inscripción cerrada ({len(cerrados)})", "Quiero ver los seminarios con inscripción cerrada",
            corto="Inscripción cerrada", plantilla=self.name,
            parametros={"consulta": consulta, "tipo": "seminario", "modalidad": params.modalidad, "solo_cerradas": True},
        )
        if not abiertos:
            return Salida(
                f"Por ahora ningún seminario{sobre} tiene la inscripción abierta. "
                "Puede ver los que tienen la inscripción cerrada:",
                (ver_cerrados,), (BusquedaRealizada(0),),
            )
        n = len(abiertos)
        salida = vistas.lista_de_programas(abiertos, (
            f"{'Este seminario' if n == 1 else f'Estos {n} seminarios'}{sobre} "
            f"{'tiene' if n == 1 else 'tienen'} la inscripción abierta. Elija una opción para ver su información:"
        ))
        return replace(salida, opciones=(*salida.opciones, ver_cerrados))


class PlantillaProximasConvocatorias(Plantilla):
    name = "proximas_convocatorias"
    respuesta = TipoRespuesta.SELECCION
    description = (
        "La persona pregunta qué abre, empieza o se dicta en una fecha o período («qué abre en "
        "noviembre», «qué empieza pronto»). Lista lo que empieza en ese rango."
    )

    class Params(BaseModel):
        desde: str = Field(default="", description="Primer día del período, AAAA-MM-DD. Vacío = desde hoy.")
        hasta: str = Field(default="", description="Último día del período, AAAA-MM-DD. Vacío = sin tope.")
        tipo: Tipo = "cualquiera"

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
        # Los seminarios son muchos: no se mezclan con las ofertas; quedan detrás de un botón.
        seminarios = [x for x in encontradas if x[0].categoria is Categoria.SEMINARIO]
        ver_seminarios: tuple[Opcion, ...] = ()
        if seminarios and len(seminarios) < len(encontradas):
            encontradas = [x for x in encontradas if x[0].categoria is not Categoria.SEMINARIO]
            ver_seminarios = (Opcion(
                f"Seminarios ({len(seminarios)})", "¿Qué seminarios abren pronto?", corto="Seminarios",
                plantilla=self.name, parametros={"desde": params.desde, "hasta": params.hasta, "tipo": "seminario"},
            ),)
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
            vistas.opcion_programa(
                p,
                (f"Comenzó el {vistas.fecha(c.fecha_inicio)}" if reciente and c.fecha_inicio < ctx.hoy
                         else f"Empieza el {vistas.fecha(c.fecha_inicio)}"),
            )
            for p, c in encontradas[: vistas.MAX_LISTA]
        ) + ver_seminarios
        encabezado = ("Próximos comienzos"
                      if reciente
                      else f"{vistas.plural(tipo).capitalize() if tipo else 'Propuestas'} que comienzan {periodo}")
        titulos = ", ".join(p.nombre for p, _ in encontradas[: vistas.MAX_LISTA])
        return Salida(
            f"{encabezado}. "
            f"Elija una opción para ver su información:{nota}",
            opciones,
            (BusquedaRealizada(len(encontradas)),),
            resumen_historial=vistas.resumen_historial(f"{encabezado}: {titulos}"),
        )


class PlantillaElegirPrograma(Plantilla):
    """La publicación presenta varias propuestas: se ofrecen para que la persona elija una."""

    name = "elegir_programa"
    respuesta = TipoRespuesta.SELECCION
    description = "Solo para comentarios: lista las propuestas de una publicación."
    para_ia = False

    class Params(BaseModel):
        programas: list[str] = Field(min_length=2, max_length=10, description="Títulos de las propuestas.")

    def __init__(self, resolver: ResolverPrograma) -> None:
        self._resolver = resolver

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        opciones = await self.opciones(params.programas)
        if not opciones:
            return Salida(vistas.TEXTO_COMENTARIO_ACLARAR, vistas.MENU_INICIAL)
        return Salida(vistas.TEXTO_ELEGIR_PROGRAMA, opciones, (BusquedaRealizada(len(opciones)),))

    async def opciones(self, nombres: list[str]) -> tuple:
        """Una opción por cada título que se resuelve a un programa del sitio."""
        elegidos: list[ResumenPrograma] = []
        for nombre in nombres:
            resolucion = await self._resolver.ejecutar(nombre, aproximar=False)
            if resolucion.estado == "unico":
                candidato = resolucion.programas[0]
            else:  # varios tipos o varios resultados: solo vale el título exacto
                candidato = next(
                    (p for p in resolucion.programas if p.nombre.casefold() == nombre.strip().casefold()), None
                )
            if candidato is not None and all(candidato.id != e.id or candidato.categoria != e.categoria for e in elegidos):
                elegidos.append(candidato)
        return tuple(vistas.opcion_programa(p, vistas.singular(p.tipo)) for p in elegidos)


Aspecto = Literal[
    "general", "requisitos", "modalidad", "fechas", "inscripcion", "duracion", "reconocimiento"
]


class PlantillaFichaPrograma(Plantilla):
    name = "ficha_programa"
    respuesta = TipoRespuesta.INFORMATIVA
    description = (
        "La persona quiere información de UN programa concreto (nombre, sigla o «ese programa»): "
        "requisitos, modalidad, fechas, inscripción, duración, reconocimiento, o un resumen. "
        "Usar esta ficha, en lugar de preguntas_frecuentes, para dudas de un programa mencionado o en foco. "
        "Si pregunta si puede cursarlo por sus estudios previos, usar aspecto=requisitos. "
        "Si pregunta si un seminario le sirve o se acredita para una maestría o un doctorado, "
        "usar el seminario como programa y aspecto=reconocimiento. "
        "Dejar programa vacío si solo menciona su formación (por ejemplo, archivística); "
        "usar el programa en foco o pedir que identifique el programa."
    )

    class Params(BaseModel):
        programa: str = Field(default="", description="Excluí la formación previa y las fechas.")
        tipo: Tipo = "cualquiera"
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
        texto_usuario = ctx.texto_usuario.strip()
        tipo_filtro = a_tipo(params.tipo)

        # Desempate efímero cuando el selector repite el nombre en foco pero el usuario envió una sigla sola
        if (
            foco is not None
            and texto_usuario
            and texto_usuario.isalnum()
            and params.programa.strip() == foco.nombre
        ):
            res_sigla = await self._resolver.ejecutar(texto_usuario, tipo_filtro, aproximar=False)
            if res_sigla.estado == "unico":
                elegido = res_sigla.programas[0]
                return await self.por_id(elegido.categoria, elegido.id, params.aspecto)

        if params.programa.strip():
            resolucion = await self._resolver.ejecutar(params.programa, tipo_filtro)
            if resolucion.estado != "unico":
                return vistas.salida_de_resolucion(resolucion, params.programa, self._correo, aspecto=params.aspecto)
            elegido = resolucion.programas[0]
            categoria, id = elegido.categoria, elegido.id
        elif foco is not None:
            categoria, id = foco.categoria, foco.id
        else:
            return vistas.pedir_programa_para_ficha()

        return await self.por_id(categoria, id, params.aspecto)

    async def por_id(self, categoria: Categoria, id: int, aspecto: Aspecto) -> Salida:
        ficha = await self._obtener.ejecutar(categoria, id)
        if ficha is None:
            return vistas.ficha_no_publicada(self._correo)
        return Salida(
            vistas.ficha(ficha, aspecto, self._correo),
            vistas.opciones_de_ficha(ficha),
            (ProgramaConsultado(ficha.foco),),
            resumen_historial=vistas.resumen_ficha(ficha, aspecto),
        )
