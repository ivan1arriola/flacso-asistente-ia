"""Intenciones que el asistente entiende. Cualquier otra cosa es FUERA_DE_ALCANCE."""

from enum import StrEnum


class Intencion(StrEnum):
    SALUDO = "saludo"
    BUSCAR_PROGRAMAS = "buscar_programas"
    DETALLE_PROGRAMA = "detalle_programa"
    EVENTOS = "eventos"
    PREGUNTAS_FRECUENTES = "preguntas_frecuentes"
    CONVENIOS = "convenios"
    CONTACTO = "contacto"
    PRECIOS = "precios"
    FUERA_DE_ALCANCE = "fuera_de_alcance"
