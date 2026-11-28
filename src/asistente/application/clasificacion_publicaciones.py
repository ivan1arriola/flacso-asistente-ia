"""Identifica propuestas explícitas en el texto público de una publicación."""

import re
import unicodedata

from asistente.domain.busqueda import contiene_titulo
from asistente.domain.programas import TIPOS, TIPOS_SINGULAR, ResumenPrograma


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize('NFD', texto.casefold())
    texto = ''.join(c for c in texto if unicodedata.category(c) != 'Mn')
    return ' '.join(re.findall(r'[^\W_]+', texto, re.UNICODE))


_TIPOS_POR_PALABRA = {
    **{_normalizar(v): k for k, v in TIPOS_SINGULAR.items()},
    **{_normalizar(v): k for k, v in TIPOS.items()},
}


def clasificar_publicacion(texto: str, programas: list[ResumenPrograma]) -> list[ResumenPrograma]:
    """Solo títulos completos, abreviaturas oficiales o alias explícitos; nunca por temas."""
    palabras = _normalizar(texto).split()
    texto_normal = f" {' '.join(palabras)} "
    tipos_en_texto = {_TIPOS_POR_PALABRA[p] for p in palabras if p in _TIPOS_POR_PALABRA}
    encontrados = []
    for programa in programas:
        alias = (programa.abreviacion, *programa.alias)
        tipo_compatible = not tipos_en_texto or programa.tipo not in TIPOS or programa.tipo in tipos_en_texto
        coincide = (tipo_compatible and contiene_titulo(texto, programa.nombre)) or any(
            len(_normalizar(a).replace(' ', '')) >= 2 and f' {_normalizar(a)} ' in texto_normal
            for a in alias if a.strip()
        )
        if coincide:
            encontrados.append(programa)
    return encontrados
