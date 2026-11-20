"""Elegir una opción mostrada escribiendo su número o su posición («2», «la segunda»).

En un mensaje directo las opciones no siempre se pueden tocar: la persona puede escribir.
Se resuelve acá, antes de la IA, con las opciones del mensaje anterior. Solo cuentan las que se
eligen (no los enlaces), en el orden en que se mostraron.
"""

import re
import unicodedata

from asistente.application.respuesta import Opcion

_ORDINALES = {
    "primera": 1, "primero": 1, "segunda": 2, "segundo": 2, "tercera": 3, "tercero": 3,
    "cuarta": 4, "cuarto": 4, "quinta": 5, "quinto": 5, "sexta": 6, "sexto": 6,
    "septima": 7, "septimo": 7, "octava": 8, "octavo": 8, "novena": 9, "noveno": 9,
    "decima": 10, "decimo": 10,
    "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
    "ocho": 8, "nueve": 9, "diez": 10,
}
_ULTIMA = {"ultima", "ultimo"}
_RELLENO = {"la", "el", "las", "los", "opcion", "numero", "n", "quiero", "elijo", "me", "interesa", "por", "favor", "esa", "ese"}


def _palabras(texto: str) -> list[str]:
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto.casefold()) if unicodedata.category(c) != "Mn"
    )
    return re.findall(r"[a-z0-9]+", sin_tildes)


def resolver_opcion(texto: str, opciones: tuple[Opcion, ...]) -> Opcion | None:
    """La opción a la que se refiere el texto, o None si no es una referencia clara."""
    elegibles = [o for o in opciones if not o.es_enlace]
    if not elegibles:
        return None
    coincidencias = [o for o in elegibles if o.texto_al_elegir == texto]
    if len(coincidencias) == 1:
        return coincidencias[0]
    restantes = [p for p in _palabras(texto) if p not in _RELLENO]
    if len(restantes) != 1:  # «2 maestrías» no es una elección: es otra consulta
        return None
    palabra = restantes[0]
    if palabra in _ULTIMA:
        return elegibles[-1]
    posicion = int(palabra) if palabra.isdigit() else _ORDINALES.get(palabra)
    if posicion is None or not 1 <= posicion <= len(elegibles):
        return None
    return elegibles[posicion - 1]
