"""Moderación de comentarios: cuándo un comentario merece que una persona lo mire.

El sistema nunca oculta ni elimina por su cuenta: marca lo sospechoso y una persona decide (ocultar, eliminar
o falsa alarma). Ante la duda no se marca: un aviso de más cansa y termina ignorándose.
"""

from dataclasses import dataclass
from typing import Literal

Categoria = Literal["insulto", "odio", "amenaza", "spam", "ninguna"]
Confianza = Literal["alta", "media", "baja"]

NOMBRES_CATEGORIA = {
    "insulto": "insulto o ataque personal",
    "odio": "discurso de odio o discriminación",
    "amenaza": "amenaza",
    "spam": "spam o posible estafa",
}


@dataclass(frozen=True)
class Veredicto:
    hostil: bool
    categoria: Categoria
    confianza: Confianza
    motivo: str = ""  # una frase del modelo; es solo para quien revisa, nunca se muestra al público


def es_sospechoso(v: Veredicto) -> bool:
    """Hostil, con categoría y con confianza al menos media. Lo dudoso (baja) no se marca."""
    return v.hostil and v.categoria != "ninguna" and v.confianza in ("alta", "media")
