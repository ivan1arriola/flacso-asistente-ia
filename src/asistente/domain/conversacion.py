"""Estados de la conversación (híbrido).

Gemini conversa libremente; el código solo rige esta máquina de estados, que se
actualiza con lo que hacen las herramientas y se informa al modelo en cada turno.

    INICIO ──búsqueda──▶ EXPLORANDO ◀──búsqueda── EN_PROGRAMA
       │                     │  ▲                     ▲  │
       └──programa consultado┴──┴─────────────────────┘  │
    cualquier etapa ──derivación ofrecida──▶ DERIVADO ◀───┘
    DERIVADO ──búsqueda──▶ EXPLORANDO   DERIVADO ──programa──▶ EN_PROGRAMA
"""

from dataclasses import dataclass, replace
from enum import StrEnum

from asistente.domain.programas import Categoria


class Etapa(StrEnum):
    INICIO = "inicio"
    EXPLORANDO = "explorando"
    EN_PROGRAMA = "en_programa"
    DERIVADO = "derivado"


@dataclass(frozen=True)
class Foco:
    """Programa sobre el que se está conversando («ese posgrado»)."""

    categoria: Categoria
    id: int
    nombre: str


@dataclass(frozen=True)
class EstadoConversacion:
    etapa: Etapa = Etapa.INICIO
    foco: Foco | None = None


@dataclass(frozen=True)
class BusquedaRealizada:
    resultados: int


@dataclass(frozen=True)
class ProgramaConsultado:
    foco: Foco


@dataclass(frozen=True)
class DerivacionOfrecida:
    pass


EventoConversacion = BusquedaRealizada | ProgramaConsultado | DerivacionOfrecida


def transicion(estado: EstadoConversacion, evento: EventoConversacion) -> EstadoConversacion:
    match evento:
        case ProgramaConsultado(foco=foco):
            return replace(estado, etapa=Etapa.EN_PROGRAMA, foco=foco)
        case BusquedaRealizada():
            return replace(estado, etapa=Etapa.EXPLORANDO)
        case DerivacionOfrecida():
            return replace(estado, etapa=Etapa.DERIVADO)


def describir(estado: EstadoConversacion) -> str:
    """Texto que se agrega al prompt en cada turno."""
    lineas = [f"Estado de la conversación: {estado.etapa.value}."]
    if estado.foco:
        lineas.append(
            f"Programa en foco: «{estado.foco.nombre}» "
            f"({estado.foco.categoria.value}, id {estado.foco.id}). "
            "Si la persona dice «ese posgrado» o «ese seminario», se refiere a este."
        )
    if estado.etapa is Etapa.DERIVADO:
        lineas.append("Ya se ofreció el contacto de Inscripciones; no insistas en repetirlo.")
    return "\n".join(lineas)
