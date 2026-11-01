import re
import unicodedata


def _sin_tildes(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in descompuesto if unicodedata.category(c) != "Mn")


def _palabras(texto: str) -> set[str]:
    """Palabras completas, sin tildes y sin plural simple.

    Se comparan palabras enteras para que «diploma» no coincida con «diplomado».
    """
    palabras = re.findall(r"[a-z0-9]+", _sin_tildes(texto))
    return {p[:-1] if len(p) > 3 and p.endswith("s") else p for p in palabras}


def puntaje(consulta: str, texto: str) -> float:
    """Fracción de las palabras de la consulta presentes en el texto (0 a 1)."""
    buscadas = _palabras(consulta)
    if not buscadas:
        return 0.0
    return len(buscadas & _palabras(texto)) / len(buscadas)
