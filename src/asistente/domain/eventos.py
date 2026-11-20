from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Evento:
    id: int
    titulo: str
    inicio: datetime | None
    modalidad: str  # virtual | presencial | hibrida
    duracion_minutos: int | None
    lugar: str
    direccion: str
    descripcion: str
    url: str
    inscripcion_url: str = ""
    inscripcion_abierta: bool = False
    estado: str = ""
    gratuito: bool = False
