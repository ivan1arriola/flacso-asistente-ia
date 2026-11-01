from dataclasses import dataclass


@dataclass(frozen=True)
class PreguntaFrecuente:
    id: int
    pregunta: str
    respuesta: str


@dataclass(frozen=True)
class Convenio:
    id: int
    nombre: str
    descripcion: str
    url: str
