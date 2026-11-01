from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from asistente.application.respuesta import Opcion
from asistente.application.tools.base import Resultado, Tool
from asistente.application.use_cases.programas import (
    BuscarConvocatorias,
    BuscarProgramas,
    FichaPrograma,
    ObtenerPrograma,
)
from asistente.domain.conversacion import BusquedaRealizada, Foco, ProgramaConsultado
from asistente.domain.reglas import EstadoInscripcion
from asistente.domain.programas import TIPOS, TIPOS_SINGULAR, Categoria, Cohorte, Oferta

_MAX_TEXTO = 1200


def _recortar(texto: str) -> str:
    return texto if len(texto) <= _MAX_TEXTO else texto[:_MAX_TEXTO].rstrip() + "…"


def _pedir_info(nombre: str) -> str:
    return f"Quiero más información de «{nombre}»"


def _iso(fecha) -> str | None:
    return fecha.isoformat() if fecha else None


_TIPO = Literal["maestria", "diploma", "diplomado", "especializacion", "seminario", "cualquiera"]
_AYUDA_TIPO = (
    "Pasá 'tipo' solo si la persona lo dijo; si no, 'cualquiera' (no lo adivines): "
    "la herramienta le pregunta qué tipo busca."
)
_MAX_LISTA = 10


def _tipo(valor: str) -> str | None:
    return None if valor == "cualquiera" else valor


def _preguntar_tipo(conteo: dict[str, int], acotada: bool) -> Resultado:
    """Hay más de un tipo: no se listan programas, se pregunta cuál le interesa.

    Así nunca se mezclan seminarios con maestrías, diplomas o diplomados.
    """
    ordenados = {t: conteo[t] for t in TIPOS if t in conteo}
    opciones = tuple(
        Opcion(f"{TIPOS[t]} ({n})", f"Me interesan los {TIPOS[t].lower()}", corto=TIPOS[t])
        for t, n in ordenados.items()
    )
    return Resultado(
        {
            "necesita_elegir_tipo": True,
            "cantidad_por_tipo": ordenados,
            "instruccion": (
                "No listes programas. Preguntá en una línea qué tipo de propuesta le interesa; "
                "las opciones se muestran como botones, no las repitas."
            ),
        },
        (BusquedaRealizada(sum(ordenados.values())),),
        opciones,
        respuesta_directa=(
            "Encontramos propuestas de más de un tipo. ¿Cuál le interesa?"
            if acotada
            else "¿Qué tipo de propuesta le interesa?"
        ),
    )


def _conteo(tipos: list[str]) -> dict[str, int]:
    conteo: dict[str, int] = {}
    for t in tipos:
        conteo[t] = conteo.get(t, 0) + 1
    return conteo


class BuscarProgramasTool(Tool):
    name = "buscar_programas"
    description = (
        "Busca maestrías, diplomas, diplomados, especializaciones y seminarios publicados de "
        "FLACSO Uruguay por nombre o tema. Devuelve id, categoría y tipo (el enlace se da en "
        "la ficha). Si hay más de un tipo, devuelve 'necesita_elegir_tipo' en lugar de la "
        "lista. " + _AYUDA_TIPO
    )

    class Input(BaseModel):
        consulta: str = Field(default="", description="Nombre o tema, p. ej. 'género'.")
        tipo: _TIPO = "cualquiera"

    def __init__(self, caso_de_uso: BuscarProgramas) -> None:
        self._buscar = caso_de_uso

    async def run(self, args: Input) -> Resultado:
        encontrados = await self._buscar.ejecutar(args.consulta, None, _tipo(args.tipo))
        conteo = _conteo([p.tipo for p in encontrados])
        if args.tipo == "cualquiera" and len(conteo) > 1:
            return _preguntar_tipo(conteo, acotada=bool(args.consulta.strip()))
        mostrados = encontrados[:_MAX_LISTA]
        return Resultado(
            {
                "total": len(encontrados),
                "hay_mas_que_los_mostrados": len(encontrados) > len(mostrados),
                "resultados": [
                    {"id": p.id, "titulo": p.nombre, "tipo": p.tipo, "categoria": p.categoria.value}
                    for p in mostrados
                ],
                "nota": "Se muestran como lista debajo: no los enumeres en el texto.",
            },
            (BusquedaRealizada(len(encontrados)),),
            tuple(
                Opcion(p.nombre, _pedir_info(p.nombre), detalle=TIPOS_SINGULAR.get(p.tipo, p.tipo))
                for p in mostrados
            ),
        )


class BuscarConvocatoriasTool(Tool):
    name = "buscar_convocatorias"
    description = (
        "Lista las cohortes y ediciones que EMPIEZAN en un período, ordenadas por fecha. "
        "Úsala para preguntas por fechas o meses («qué abre en noviembre»). Sin fechas, lista "
        "desde hoy. Si hay más de un tipo, devuelve 'necesita_elegir_tipo' en lugar de la "
        "lista. " + _AYUDA_TIPO
    )

    class Input(BaseModel):
        desde: str = Field(default="", description="Primer día del período, AAAA-MM-DD.")
        hasta: str = Field(default="", description="Último día del período, AAAA-MM-DD.")
        tipo: _TIPO = "cualquiera"

    def __init__(self, caso_de_uso: BuscarConvocatorias) -> None:
        self._buscar = caso_de_uso

    async def run(self, args: Input) -> Resultado:
        try:
            desde = date.fromisoformat(args.desde) if args.desde else None
            hasta = date.fromisoformat(args.hasta) if args.hasta else None
        except ValueError:
            return Resultado({"error": "Las fechas deben tener el formato AAAA-MM-DD."})
        encontradas = await self._buscar.ejecutar(desde, hasta, None, _tipo(args.tipo))
        conteo = _conteo([p.tipo for p, _ in encontradas])
        if args.tipo == "cualquiera" and len(conteo) > 1:
            return _preguntar_tipo(conteo, acotada=False)
        mostradas = encontradas[:_MAX_LISTA]
        return Resultado(
            {
                "total": len(encontradas),
                "hay_mas_que_las_mostradas": len(encontradas) > len(mostradas),
                "resultados": [
                    {
                        "id": p.id,
                        "titulo": p.nombre,
                        "tipo": p.tipo,
                        "categoria": p.categoria.value,
                        "convocatoria": c.nombre,
                        "estado": c.estado,
                        "inicio": _iso(c.fecha_inicio),
                        "fin": _iso(c.fecha_fin),
                        "modalidad": c.modalidad,
                    }
                    for p, c in mostradas
                ],
                "nota": "Se muestran como lista debajo: no los enumeres en el texto.",
            },
            (BusquedaRealizada(len(encontradas)),),
            tuple(
                Opcion(
                    p.nombre,
                    _pedir_info(p.nombre),
                    detalle=f"Empieza el {c.fecha_inicio:%d/%m/%Y}",
                )
                for p, c in mostradas
            ),
        )


class ObtenerProgramaTool(Tool):
    name = "obtener_programa"
    description = (
        "Devuelve la ficha de un programa: presentación, duración, carga horaria, "
        "créditos, requisitos de ingreso, modalidad, fechas y estado de la inscripción. "
        "Usa el id y la categoría que entregó buscar_programas."
    )

    class Input(BaseModel):
        id: int = Field(description="Id devuelto por buscar_programas.")
        categoria: Literal["oferta", "seminario"]

    def __init__(self, caso_de_uso: ObtenerPrograma) -> None:
        self._obtener = caso_de_uso

    async def run(self, args: Input) -> Resultado:
        ficha = await self._obtener.ejecutar(Categoria(args.categoria), args.id)
        if ficha is None:
            return Resultado({"error": "No existe un programa publicado con ese id."})
        programa = ficha.programa
        foco = Foco(
            Categoria(args.categoria),
            programa.id,
            programa.nombre,
            programa.url,
            ficha.inscripcion is EstadoInscripcion.ABIERTA,
        )
        return Resultado(
            self._serializar(ficha),
            (ProgramaConsultado(foco),),
            self._opciones(ficha),
        )

    @staticmethod
    def _opciones(ficha: FichaPrograma) -> tuple[Opcion, ...]:
        p, c = ficha.programa, ficha.convocatoria
        opciones = []
        if p.url:
            opciones.append(Opcion("Ver programa", url=p.url))
        if c is not None and c.preinscripcion_abierta and c.preinscripcion_url:
            opciones.append(Opcion("Preinscribirme", url=c.preinscripcion_url))
        opciones.append(
            Opcion("Recibir valores", "Quiero recibir los valores de este programa por correo")
        )
        return tuple(opciones)

    @staticmethod
    def _serializar(ficha: FichaPrograma) -> dict[str, Any]:
        p = ficha.programa
        c = ficha.convocatoria
        datos: dict[str, Any] = {
            "titulo": p.nombre,
            "enlace": p.url,
            "presentacion": _recortar(p.presentacion),
            "carga_horaria": p.carga_horaria,
            "creditos": p.creditos,
            "estado_inscripcion": ficha.inscripcion.value,
            "convocatoria": None
            if c is None
            else {
                "nombre": f"Cohorte {c.numero}" if isinstance(c, Cohorte) else c.nombre,
                "estado": c.estado,
                "modalidad": c.modalidad,
                "inicio": _iso(c.fecha_inicio),
                "fin": _iso(c.fecha_fin),
                "enlace_preinscripcion": c.preinscripcion_url if c.preinscripcion_abierta else None,
            },
        }
        if isinstance(p, Oferta):
            datos |= {
                "tipo": p.tipo,
                "duracion_meses": p.duracion_meses,
                "requisitos_ingreso": _recortar(p.requisitos_ingreso),
                "perfil_ingreso": _recortar(p.perfil_ingreso),
                "reconocido_mec": p.reconocido_mec,
            }
        else:
            datos |= {
                "tipo": "seminario",
                "objetivo_general": _recortar(p.objetivo_general),
                "forma_aprobacion": _recortar(p.forma_aprobacion),
                "acredita_maestria": p.acredita_maestria,
                "acredita_doctorado": p.acredita_doctorado,
            }
        return datos
