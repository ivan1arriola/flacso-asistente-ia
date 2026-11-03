from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class Categoria(StrEnum):
    """Las ofertas (posgrados) y los seminarios son entidades distintas."""

    OFERTA = "oferta"
    SEMINARIO = "seminario"


# Tipos del catálogo y cómo se nombran en plural. El orden es el de las opciones que se
# ofrecen. Diploma y Diplomado son tipos distintos; los seminarios no son posgrados.
TIPOS = {
    "maestria": "Maestrías",
    "diploma": "Diplomas",
    "diplomado": "Diplomados",
    "especializacion": "Especializaciones",
    "seminario": "Seminarios",
}
TIPOS_SINGULAR = {
    "maestria": "Maestría",
    "diploma": "Diploma",
    "diplomado": "Diplomado",
    "especializacion": "Especialización",
    "seminario": "Seminario",
}


@dataclass(frozen=True)
class Foco:
    """Programa sobre el que se está conversando («ese posgrado»)."""

    categoria: Categoria
    id: int
    nombre: str
    url: str = ""
    inscripcion_abierta: bool = False  # al momento de consultar la ficha


@dataclass(frozen=True)
class ResumenPrograma:
    id: int
    nombre: str
    tipo: str  # maestria, diploma, diplomado, seminario... (Diploma ≠ Diplomado)
    categoria: Categoria
    url: str
    abreviacion: str = ""
    alias: tuple[str, ...] = ()


_ROMANOS = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
            (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def a_romano(numero: int) -> str:
    """6 → «VI». Fuera de 1–3999 no hay romano válido: se deja el número tal cual."""
    if not 1 <= numero <= 3999:
        return str(numero)
    texto = ""
    for valor, letras in _ROMANOS:
        veces, numero = divmod(numero, valor)
        texto += letras * veces
    return texto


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

    @property
    def nombre(self) -> str:
        """Las cohortes se numeran en romanos: «Cohorte VI»."""
        return f"Cohorte {a_romano(self.numero)}"


@dataclass(frozen=True)
class Convocatoria:
    """Cohorte de una oferta o edición de un seminario, vista desde el calendario."""

    categoria: Categoria
    programa_id: int
    nombre: str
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
