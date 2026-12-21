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


# FLACSO Uruguay solo dicta posgrados, y hoy ningún doctorado.
_DOCTORADO = _palabras("doctorado doctorados phd")
_GRADO = _palabras("licenciatura licenciaturas tecnicatura tecnicaturas")
_CONTEXTO_GRADO = _palabras("carrera carreras estudio estudios curso cursos")  # «título de grado» es un requisito
PALABRAS_DE_NIVEL = _DOCTORADO | _GRADO | {"grado"}


def nivel_no_ofrecido(texto: str) -> str | None:
    """«doctorado» o «grado» si se pide un nivel que FLACSO Uruguay no ofrece; None si no."""
    palabras = _palabras(texto)
    if palabras & _DOCTORADO:
        return "doctorado"
    if palabras & _GRADO or "grado" in palabras and palabras & _CONTEXTO_GRADO:
        return "grado"
    return None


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
    palabras = _palabras(texto) - _PALABRAS_VACIAS
    variantes = {"presenciale", "presencialidad", "presencialidade"}
    if palabras & variantes:
        return (palabras - variantes) | {"presencial"}
    return palabras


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


_CONECTORES_SIGLA = frozenset(
    {
        "a", "al", "ante", "bajo", "con", "contra", "de", "del", "desde", "durante",
        "e", "el", "en", "entre", "hacia", "hasta", "la", "las", "lo", "los", "para",
        "por", "segun", "sin", "sobre", "tras", "un", "una", "unas", "unos", "y", "o", "u",
    }
)


def _tokens(texto: str) -> list[str]:
    """Tokens alfanuméricos en minúscula y sin tildes, sin recortar la «s» final."""
    return re.findall(r"[a-z0-9]+", _sin_tildes(texto))


def palabras_aproximadas(texto: str) -> set[str]:
    """Compara variantes de diploma y plurales en -es en el respaldo del catálogo."""
    # shortcut: plural regular en -es tras d/l/n/r/z, ampliar si aparecen otros casos reales.
    tokens = [re.sub(r"([dlnrz])es$", r"\1", p) if len(p) > 5 else p for p in _tokens(texto)]
    palabras = palabras_clave(" ".join(tokens))
    variantes = {"diplomado", "diplomatura"}
    if palabras & variantes:
        return (palabras - variantes) | {"diploma"}
    return palabras


def siglas_derivadas(nombre: str) -> set[str]:
    """Siglas derivadas del título con reglas explícitas (mínimo 3 caracteres).

    Toma la inicial de cada palabra significativa (con y sin la conjunción «y»).
    No omite palabras sustantivas como «especialización» para no fusionar Diploma y Diplomado.
    """
    palabras = _tokens(nombre)
    sin_y = "".join(p[0] for p in palabras if p not in _CONECTORES_SIGLA)
    con_y = "".join(p[0] for p in palabras if p not in (_CONECTORES_SIGLA - {"y"}))
    return {s for s in (sin_y, con_y) if len(s) >= 3}


def coincide_alias(consulta: str, alias: str, nombre: str, tipo: str) -> bool:
    """True si la consulta identifica el alias/abreviación y el resto de sus palabras
    significativas (p. ej. el tipo «diploma» vs «diplomado») coinciden con el programa."""
    buscada = _tokens(alias)
    texto = _tokens(consulta)
    n = len(buscada)
    if not n or len(texto) < n:
        return False
    palabras_programa = _palabras(f"{nombre} {tipo}")
    for i in range(len(texto) - n + 1):
        if texto[i : i + n] == buscada:
            resto = texto[:i] + texto[i + n :]
            if not resto:
                return True
            significativas = _palabras(" ".join(resto)) - _PALABRAS_VACIAS
            if significativas <= palabras_programa:
                return True
    return False
