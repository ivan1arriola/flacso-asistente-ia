"""Respuestas institucionales: eventos, preguntas frecuentes, convenios y contacto."""

from pydantic import BaseModel, Field

from asistente.application.respuesta import Opcion
from asistente.application.respuestas import vistas
from asistente.application.respuestas.base import Contexto, Plantilla, Salida
from asistente.application.respuestas.parametros import Tipo, a_tipo
from asistente.application.respuestas.programas import Aspecto, PlantillaElegirPrograma, PlantillaFichaPrograma
from asistente.application.use_cases.contacto import ObtenerContacto
from asistente.application.use_cases.eventos import ListarEventos
from asistente.application.use_cases.institucional import (
    BuscarPreguntasFrecuentes,
    ListarConvenios,
)
from asistente.application.use_cases.programas import ResolverPrograma
from asistente.domain.busqueda import palabras_clave, puntaje
from asistente.domain.conversacion import BusquedaRealizada, DerivacionOfrecida


class PlantillaEventos(Plantilla):
    name = "eventos"
    description = "La persona pregunta por charlas, eventos o actividades abiertas (próximas)."

    class Params(BaseModel):
        consulta: str = Field(default="", description="Tema o título del evento, si lo mencionó.")

    def __init__(self, listar: ListarEventos) -> None:
        self._listar = listar

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        return self.presentar(await self._listar.ejecutar(params.consulta, True), params.consulta)

    @staticmethod
    def presentar(eventos: list, consulta: str = "") -> Salida:
        """El texto y los botones de enlace de una lista de eventos (también para los de una publicación)."""
        if not eventos:
            sobre = f" sobre «{consulta.strip()}»" if consulta.strip() else ""
            return Salida(f"No hay eventos próximos publicados{sobre}.")
        bloques = []
        for e in eventos:
            cuando = (
                f"{e.inicio:%d/%m/%Y %H:%M}" if e.inicio else "Fecha a confirmar"
            )
            donde = " · ".join(x for x in (e.modalidad.capitalize() if e.modalidad else "", e.lugar) if x)
            lineas = [f"- {e.titulo}", f"  {cuando}" + (f" · {donde}" if donde else "")]
            if e.gratuito:
                lineas.append("  Gratuito.")
            if e.inscripcion_url and e.inscripcion_abierta:
                lineas.append(f"  Inscripción: {e.inscripcion_url}")
            elif e.url:
                lineas.append(f"  {e.url}")
            bloques.append("\n".join(lineas))
        tema = f" sobre «{vistas.recortar(consulta, 60)}»" if consulta else ""
        titulos = ", ".join(e.titulo for e in eventos)
        cierre = (
            "\n\nPara inscribirse, ingrese a la página del evento y use el botón «Inscribirme»."
            if any(e.url and not e.inscripcion_url for e in eventos) else ""
        )
        return Salida(
            "Próximos eventos:\n\n" + "\n\n".join(bloques) + cierre,
            opciones=tuple(
                Opcion(e.titulo, url=enlace, corto="Inscribirme" if len(eventos) == 1 and enlace != e.url else "")
                for e in eventos
                if (enlace := (e.inscripcion_url if e.inscripcion_abierta else "") or e.url)
            ),
            resumen_historial=vistas.resumen_historial(f"eventos mostrados{tema}: {titulos}"),
        )


class PlantillaVinculosPublicacion(Plantilla):
    """La publicación está vinculada a eventos (y quizá a varios programas): se muestran con sus enlaces."""

    name = "vinculos_publicacion"
    description = "Solo para publicaciones etiquetadas: programas y eventos vinculados."
    para_ia = False

    class Params(BaseModel):
        programas: list[str] = Field(default_factory=list, max_length=10)
        eventos: list[int] = Field(default_factory=list, max_length=10)

    def __init__(self, elegir: PlantillaElegirPrograma, eventos: PlantillaEventos, listar: ListarEventos) -> None:
        self._elegir, self._eventos, self._listar = elegir, eventos, listar

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        vigentes = [e for e in await self._listar.ejecutar("", True, 50) if e.id in params.eventos]
        salida = self._eventos.presentar(vigentes)
        opciones = await self._elegir.opciones(params.programas)
        if not opciones:
            return salida
        if not vigentes:
            return Salida(vistas.TEXTO_ELEGIR_PROGRAMA, opciones, (BusquedaRealizada(len(opciones)),))
        return Salida(f"{vistas.TEXTO_ELEGIR_PROGRAMA}\n\n{salida.texto}", opciones + salida.opciones,
                      (BusquedaRealizada(len(opciones)),), resumen_historial=salida.resumen_historial)


class PlantillaPreguntasFrecuentes(Plantilla):
    name = "preguntas_frecuentes"
    description = (
        "Duda general de la institución (trámites, becas, certificados, plataforma, "
        "funcionamiento). Si la duda es sobre un programa mencionado o en foco, usar ficha_programa. "
        "Para saber si puede cursar por su formación previa, usar ficha_programa con aspecto requisitos."
    )

    _ASPECTOS: dict[Aspecto, set[str]] = {
        "modalidad": {"modalidad", "presencial", "virtual", "virtualidad", "hibrido", "semipresencial"},
        "requisitos": {"requisito", "ingreso", "titulo", "formacion"},
        "duracion": {"duracion", "dura", "hora", "credito"},
        "fechas": {"fecha", "inicio", "inicia", "empieza", "comienza", "calendario"},
        "inscripcion": {"inscripcion", "preinscripcion", "inscribirme", "inscribo"},
        "reconocimiento": {"reconocimiento", "reconocido", "acreditacion", "mec"},
    }

    class Params(BaseModel):
        consulta: str = Field(description="La duda, en pocas palabras, tal como la escribió.")

    def __init__(
        self, buscar: BuscarPreguntasFrecuentes, ficha: PlantillaFichaPrograma, correo_general: str
    ) -> None:
        self._buscar = buscar
        self._ficha = ficha
        self._correo = correo_general

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        encontradas = await self._buscar.ejecutar(params.consulta)
        if not encontradas:
            foco = ctx.estado.foco
            if foco is None:
                return vistas.sin_pregunta_frecuente(self._correo)
            claves = palabras_clave(params.consulta)
            aspecto = next((a for a, palabras in self._ASPECTOS.items() if claves & palabras), "general")
            return await self._ficha.por_id(foco.categoria, foco.id, aspecto)
        return vistas.pregunta_frecuente(encontradas[0], encontradas[1:])


class PlantillaConvenios(Plantilla):
    name = "convenios"
    description = (
        "La persona pregunta por convenios institucionales o por descuentos/becas de un convenio "
        "(«trabajo en ANEP, ¿hay convenio?»)."
    )

    class Params(BaseModel):
        institucion: str = Field(default="", description="Institución mencionada, si la hay.")

    def __init__(self, listar: ListarConvenios, correo_general: str) -> None:
        self._listar = listar
        self._correo = correo_general

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        convenios = await self._listar.ejecutar()
        cierre = (
            "Las condiciones y el alcance de cada convenio se confirman con Inscripciones: "
            f"{vistas.escribir_a(self._correo)}."
        )
        if not convenios:
            return Salida(f"No hay convenios publicados en este momento. {cierre}")

        buscada = params.institucion.strip()
        if buscada:
            coinciden = [c for c in convenios if puntaje(buscada, c.nombre) == 1.0]
            if not coinciden:
                return Salida(
                    f"No encontramos un convenio con «{buscada}». Contamos con convenios con "
                    f"{len(convenios)} instituciones. {cierre}"
                )
            bloques = []
            for c in coinciden[:3]:
                lineas = [f"- {c.nombre}"]
                if c.descripcion:
                    lineas.append(f"  {vistas.recortar(c.descripcion, 300)}")
                if c.url:
                    lineas.append(f"  {c.url}")
                bloques.append("\n".join(lineas))
            titulos = ", ".join(c.nombre for c in coinciden[:3])
            return Salida(
                "Existe convenio con:\n\n" + "\n\n".join(bloques) + f"\n\n{cierre}",
                resumen_historial=vistas.resumen_historial(f"convenios mostrados: {titulos}"),
            )

        nombres = "\n".join(f"- {c.nombre}" for c in convenios[:10])
        resto = f"\n… y {len(convenios) - 10} más." if len(convenios) > 10 else ""
        titulos = ", ".join(c.nombre for c in convenios[:10])
        return Salida(
            f"Contamos con convenios con {len(convenios)} instituciones. Algunas de ellas:\n\n"
            f"{nombres}{resto}\n\nIndíquenos la institución para ver su convenio. {cierre}",
            resumen_historial=vistas.resumen_historial(f"convenios mostrados ({len(convenios)}): {titulos}"),
        )


class PlantillaContacto(Plantilla):
    name = "contacto"
    description = (
        "La persona pide un correo de contacto o hablar con una persona del equipo. "
        "Si es por un programa en particular, indicarlo."
    )

    class Params(BaseModel):
        programa: str = ""
        tipo: Tipo = "cualquiera"
        institucional: bool = Field(default=False, description="Verdadero si pide el correo general de Inscripciones.")

    def __init__(self, resolver: ResolverPrograma, contacto: ObtenerContacto) -> None:
        self._resolver = resolver
        self._contacto = contacto

    async def ejecutar(self, params: Params, ctx: Contexto) -> Salida:
        categoria, id, nombre = None, None, ""
        if not params.institucional and params.programa.strip():
            res = await self._resolver.ejecutar(params.programa, a_tipo(params.tipo))
            if res.estado == "unico":
                elegido = res.programas[0]
                categoria, id, nombre = elegido.categoria, elegido.id, elegido.nombre
        elif not params.institucional and ctx.estado.foco is not None:
            f = ctx.estado.foco
            categoria, id, nombre = f.categoria, f.id, f.nombre

        contacto = await self._contacto.ejecutar(categoria, id)
        if contacto is None:
            return Salida("No tenemos un correo de contacto disponible en este momento.")
        texto = (
            f"Para consultas sobre «{nombre}» puede escribir a {contacto.correo}."
            if contacto.de_programa
            else f"Puede escribirnos a {contacto.correo}."
        )
        return Salida(texto, (), (DerivacionOfrecida(),))
