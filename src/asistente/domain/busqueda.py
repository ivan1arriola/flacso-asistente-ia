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


def cantidad_palabras(texto: str) -> int:
    return len(_palabras(texto))


_PALABRAS_VACIAS = _palabras(
    "a al algo algun alguna algunos algunas ante antes bajo con contra de del desde "
    "durante e el ella ellas ello ellos en entre era es esa esas ese esos esta estas "
    "este estos esto estoy ha hasta hay la las le les lo los me mi mis mucho muy "
    "ni no nos nosotros o otra otras otro otros para pero por porque que quien quienes "
    "se ser si sin sobre son soy su sus te ti tiene tienen todo todos tu tus un una "
    "uno unos unas usted ustedes vos yo y ya como cual cuales cuando cuanto cuantos "
    "cuanta cuantas donde puedo puede pueden podemos quiero quiere quieren necesito "
    "necesita necesitan saber quisiera podria podrian sea sean"
)


def palabras_clave(texto: str) -> set[str]:
    """Palabras significativas, sin tildes ni plural simple."""
    return _palabras(texto) - _PALABRAS_VACIAS


def puntaje_clave(consulta: str, texto: str) -> float:
    """Fracción de las palabras clave de la consulta presentes en el texto (0 a 1)."""
    buscadas = palabras_clave(consulta)
    if not buscadas:
        return 0.0
    return len(buscadas & palabras_clave(texto)) / len(buscadas)


def _secuencia(texto: str) -> list[str]:
    palabras = re.findall(r"[a-z0-9]+", _sin_tildes(texto))
    return [p[:-1] if len(p) > 3 and p.endswith("s") else p for p in palabras]


def contiene_titulo(consulta: str, titulo: str) -> bool:
    """La consulta trae el título completo, en orden (p. ej. al tocar una opción de la lista).

    Tener las mismas palabras en otro orden no alcanza: «género y cambio climático» no
    es el título «Cambio Climático y Género», sino un tema que otros programas comparten.
    """
    buscada, texto = _secuencia(titulo), _secuencia(consulta)
    n = len(buscada)
    return n >= 2 and any(texto[i : i + n] == buscada for i in range(len(texto) - n + 1))


def puntaje(consulta: str, texto: str) -> float:
    """Fracción de las palabras de la consulta presentes en el texto (0 a 1)."""
    buscadas = _palabras(consulta)
    if not buscadas:
        return 0.0
    return len(buscadas & _palabras(texto)) / len(buscadas)
