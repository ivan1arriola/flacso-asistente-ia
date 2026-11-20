"""Parámetros que varias respuestas comparten (lo que la IA completa)."""

from typing import Literal

Tipo = Literal["maestria", "diploma", "diplomado", "especializacion", "seminario", "cualquiera"]

AYUDA_TIPO = (
    "Si no lo mencionó, omitilo o usá «cualquiera». Diploma y diplomado son tipos distintos. "
    "«Diplomado de especialización» es diplomado."
)

AYUDA_PROGRAMA = (
    "Nombre, sigla o tema tal como lo escribió la persona. Omitilo si no identificó un programa "
    "o se refiere al que está en foco."
)


def a_tipo(valor: str) -> str | None:
    return None if valor == "cualquiera" else valor
