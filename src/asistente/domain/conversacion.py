"""Estado de la conversación.

Lo actualiza el código con lo que hacen las respuestas del catálogo (no la IA): una búsqueda,
un programa consultado, un contacto ofrecido o el proceso de pedir más información en curso.

    INICIO ──búsqueda──▶ EXPLORANDO ◀──búsqueda── EN_PROGRAMA
       │                     │  ▲                     ▲  │
       └──programa consultado┴──┴─────────────────────┘  │
    cualquier etapa ──derivación ofrecida──▶ DERIVADO ◀───┘
    DERIVADO ──búsqueda──▶ EXPLORANDO   DERIVADO ──programa──▶ EN_PROGRAMA
"""

from dataclasses import dataclass, replace
from enum import StrEnum

from asistente.domain.consulta_informacion import ProcesoInformacion
from asistente.domain.programas import Foco


class Etapa(StrEnum):
    INICIO = "inicio"
    EXPLORANDO = "explorando"
    EN_PROGRAMA = "en_programa"
    DERIVADO = "derivado"


@dataclass(frozen=True)
class EstadoConversacion:
    etapa: Etapa = Etapa.INICIO
    foco: Foco | None = None
    # Proceso «pedir más información» en curso; None si no hay ninguno.
    informacion: ProcesoInformacion | None = None
    # True cuando un pedido pendiente sin confirmar venció por inactividad al cargar la sesión.
    pedido_expirado: bool = False
    # Recibo opaco del último envío, válido para el turno siguiente y sin datos personales.
    registro_reciente: str = ""
    registro_simulado: bool = False


@dataclass(frozen=True)
class ConsultaRegistrada:
    id_resumen: str
    simulada: bool = False


@dataclass(frozen=True)
class BusquedaRealizada:
    resultados: int


@dataclass(frozen=True)
class ProgramaConsultado:
    foco: Foco


@dataclass(frozen=True)
class DerivacionOfrecida:
    pass


EventoConversacion = BusquedaRealizada | ProgramaConsultado | DerivacionOfrecida | ConsultaRegistrada


def transicion(estado: EstadoConversacion, evento: EventoConversacion) -> EstadoConversacion:
    match evento:
        case ProgramaConsultado(foco=foco):
            return replace(estado, etapa=Etapa.EN_PROGRAMA, foco=foco)
        case BusquedaRealizada():
            return replace(estado, etapa=Etapa.EXPLORANDO)
        case DerivacionOfrecida():
            return replace(estado, etapa=Etapa.DERIVADO)
        case ConsultaRegistrada(id_resumen=id_resumen, simulada=simulada):
            return replace(estado, registro_reciente=id_resumen, registro_simulado=simulada)
