"""Identifica propuestas explícitas en el texto público de una publicación."""

import re
import unicodedata

from asistente.domain.busqueda import contiene_titulo
from asistente.domain.programas import Categoria, ResumenPrograma


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize('NFD', texto.casefold())
    texto = ''.join(c for c in texto if unicodedata.category(c) != 'Mn')
    return ' '.join(re.findall(r'[^\W_]+', texto, re.UNICODE))


def clasificar_publicacion(texto: str, programas: list[ResumenPrograma]) -> list[ResumenPrograma]:
    """Solo títulos completos, abreviaturas oficiales o alias explícitos; nunca por temas."""
    texto_normal = f' {_normalizar(texto)} '
    encontrados = []
    for programa in programas:
        if programa.categoria is not Categoria.OFERTA:
            continue
        alias = (programa.abreviacion, *programa.alias)
        coincide = contiene_titulo(texto, programa.nombre) or any(
            len(_normalizar(a).replace(' ', '')) >= 2 and f' {_normalizar(a)} ' in texto_normal
            for a in alias if a.strip()
        )
        if coincide:
            encontrados.append(programa)
    return encontrados
