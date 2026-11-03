"""Moderación de comentarios: cuándo un comentario merece que una persona lo mire.

El sistema nunca oculta ni elimina por su cuenta: marca lo sospechoso y una persona decide (ocultar, eliminar
o falsa alarma). Ante la duda no se marca: un aviso de más cansa y termina ignorándose. Detectan varias capas
independientes (reglas propias e IA); se marca si cualquiera lo detecta, y se registra cuál fue.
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
_GRAVEDAD = ("amenaza", "odio", "insulto", "spam")  # de más a menos grave
_CONFIANZA = {"alta": 2, "media": 1, "baja": 0}


@dataclass(frozen=True)
class Veredicto:
    hostil: bool
    categoria: Categoria
    confianza: Confianza
    motivo: str = ""  # una frase para quien revisa; nunca se muestra al público
    fuentes: tuple[str, ...] = ()  # qué capas lo detectaron: «reglas», «IA»


def es_sospechoso(v: Veredicto) -> bool:
    """Hostil, con categoría y con confianza al menos media. Lo dudoso (baja) no se marca."""
    return v.hostil and v.categoria != "ninguna" and v.confianza in ("alta", "media")


def combinar(veredictos: list[Veredicto]) -> Veredicto | None:
    """Une lo que opinan varias capas: si alguna lo marca, se marca. None si no hay opiniones."""
    if not veredictos:
        return None
    marcados = [v for v in veredictos if es_sospechoso(v)]
    if not marcados:
        return veredictos[0]
    # Manda la opinión más segura; ante un empate, la más grave.
    principal = max(marcados, key=lambda v: (_CONFIANZA[v.confianza], -_GRAVEDAD.index(v.categoria)))
    fuentes = tuple(dict.fromkeys(f for v in marcados for f in v.fuentes))
    motivos = " | ".join(dict.fromkeys(v.motivo for v in marcados if v.motivo))
    # Si dos capas coinciden, la confianza sube: es lo más cercano a una confirmación.
    confianza = "alta" if len(marcados) > 1 else principal.confianza
    return Veredicto(True, principal.categoria, confianza, motivos[:400], fuentes)
