from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class Categoria(StrEnum):
    """Las ofertas (posgrados) y los seminarios son entidades distintas."""

    OFERTA = "oferta"
    SEMINARIO = "seminario"


@dataclass(frozen=True)
class ResumenPrograma:
    id: int
    nombre: str
    tipo: str  # maestria, diploma, diplomado, seminario... (Diploma ≠ Diplomado)
    categoria: Categoria
    url: str


@dataclass(frozen=True)
class Cohorte:
    """Una edición concreta de una oferta académica."""

    id: int
    numero: int
    fecha_inicio: date | None
    fecha_fin: date | None
    estado: str
    modalidad: str
    publicada: bool
    preinscripcion_abierta: bool
    preinscripcion_url: str


@dataclass(frozen=True)
class Oferta:
    id: int
    nombre: str
    tipo: str
    url: str
    correo: str
    abreviacion: str
    presentacion: str
    duracion_meses: int | None
    carga_horaria: int | None
    creditos: int | None
    requisitos_ingreso: str
    perfil_ingreso: str
    reconocido_mec: bool
    cohortes: tuple[Cohorte, ...]


@dataclass(frozen=True)
class Edicion:
    """Una edición concreta de un seminario."""

    id: int
    nombre: str
    anio: int | None
    semestre: str
    fecha_inicio: date | None
    fecha_fin: date | None
    estado: str  # planificada | en_curso | ...
    modalidad: str
    publicada: bool
    preinscripcion_abierta: bool
    preinscripcion_url: str


@dataclass(frozen=True)
class Seminario:
    id: int
    nombre: str
    url: str
    correo: str
    presentacion: str
    objetivo_general: str
    forma_aprobacion: str
    carga_horaria: int | None
    creditos: int | None
    acredita_maestria: bool
    acredita_doctorado: bool
    ediciones: tuple[Edicion, ...]
