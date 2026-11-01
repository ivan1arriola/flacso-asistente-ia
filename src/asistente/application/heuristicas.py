"""Mensajes triviales que se resuelven sin consultar al modelo.

Solo se considera trivial un mensaje hecho ENTERAMENTE de saludos, agradecimientos o
despedidas. Cualquier palabra de otra cosa («hola, ¿cuánto sale?») va al clasificador.
No incluye «ok», «dale» ni «listo»: pueden ser la respuesta a una pregunta del bot.
"""

import re
import unicodedata

_ANCLAS = {
    "hola", "holi", "holis", "ola", "buenas", "buenos", "buen", "buena", "hey", "ey",
    "gracias", "graciass", "chau", "chao", "adios", "hasta", "saludos", "abrazo",
}
_RELLENO = {
    "dias", "dia", "tardes", "noches", "tal", "que", "como", "estas", "estan", "andas", "va",
    "muchas", "muchisimas", "mil", "luego", "pronto", "nos", "vemos", "todo", "bien", "muy",
    "amable", "equipo", "flacso", "todos", "todas", "a", "y", "un", "grande", "cordial",
}
_MAX_PALABRAS = 6


def _normalizar(texto: str) -> list[str]:
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFD", texto.casefold()) if unicodedata.category(c) != "Mn"
    )
    return re.findall(r"[a-z]+", sin_acentos)


def es_trivial(texto: str) -> bool:
    palabras = _normalizar(texto)
    if not palabras or len(palabras) > _MAX_PALABRAS:
        return False
    return any(p in _ANCLAS for p in palabras) and all(
        p in _ANCLAS or p in _RELLENO for p in palabras
    )


def tipo_trivial(texto: str) -> str:
    """De qué clase es un mensaje trivial (ver `es_trivial`): saludo, agradecimiento o despedida."""
    palabras = set(_normalizar(texto))
    if palabras & {"gracias", "graciass"}:
        return "agradecimiento"
    if palabras & {"chau", "chao", "adios", "hasta"}:
        return "despedida"
    return "saludo"
