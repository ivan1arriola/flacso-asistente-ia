from typing import Any, Literal

from pydantic import BaseModel, Field

from asistente.application.tools.base import Resultado, Tool
from asistente.application.use_cases.programas import (
    BuscarProgramas,
    FichaPrograma,
    ObtenerPrograma,
)
from asistente.domain.conversacion import BusquedaRealizada, Foco, ProgramaConsultado
from asistente.domain.programas import Categoria, Cohorte, Oferta

_MAX_TEXTO = 1200


def _recortar(texto: str) -> str:
    return texto if len(texto) <= _MAX_TEXTO else texto[:_MAX_TEXTO].rstrip() + "…"


def _iso(fecha) -> str | None:
    return fecha.isoformat() if fecha else None


class BuscarProgramasTool(Tool):
    name = "buscar_programas"
    description = (
        "Busca posgrados (doctorados, maestrías, especializaciones, diplomados, diplomas) "
        "y seminarios publicados de FLACSO Uruguay por nombre o tema. Devuelve id, "
        "categoría, tipo y enlace. Sin 'consulta' lista el catálogo."
    )

    class Input(BaseModel):
        consulta: str = Field(default="", description="Nombre o tema, p. ej. 'género' o 'maestría'.")
        categoria: Literal["oferta", "seminario", "cualquiera"] = Field(
            default="cualquiera", description="'oferta' = posgrados; 'seminario' = seminarios."
        )

    def __init__(self, caso_de_uso: BuscarProgramas) -> None:
        self._buscar = caso_de_uso

    async def run(self, args: Input) -> Resultado:
        categoria = None if args.categoria == "cualquiera" else Categoria(args.categoria)
        encontrados = await self._buscar.ejecutar(args.consulta, categoria)
        return Resultado(
            {
                "total": len(encontrados),
                "resultados": [
                    {
                        "id": p.id,
                        "titulo": p.nombre,
                        "tipo": p.tipo,
                        "categoria": p.categoria.value,
                        "enlace": p.url,
                    }
                    for p in encontrados
                ],
            },
            (BusquedaRealizada(len(encontrados)),),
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
        foco = Foco(Categoria(args.categoria), programa.id, programa.nombre)
        return Resultado(self._serializar(ficha), (ProgramaConsultado(foco),))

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
