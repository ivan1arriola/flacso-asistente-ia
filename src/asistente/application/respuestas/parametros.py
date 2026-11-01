"""Parámetros que varias respuestas comparten (lo que la IA completa)."""

from typing import Literal

Tipo = Literal["maestria", "diploma", "diplomado", "especializacion", "seminario", "cualquiera"]

AYUDA_TIPO = (
    "Solo si la persona lo mencionó: maestria, diploma, diplomado, especializacion o seminario "
    "(«diplomado de especialización» es diplomado). Si no, «cualquiera»: no lo adivines."
)

AYUDA_PROGRAMA = (
    "Nombre, sigla o tema del programa tal como lo escribió la persona. Vacío si se refiere a «ese "
    "programa» y ya hay uno en foco."
)


def a_tipo(valor: str) -> str | None:
    return None if valor == "cualquiera" else valor
