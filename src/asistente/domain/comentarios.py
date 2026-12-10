"""Comentarios públicos: qué hacer según lo que escribe la persona y la publicación.

Reglas puras, sin IA ni red. Una palabra clave («género», «salud mental») apunta a una
respuesta del catálogo con sus parámetros. Si no hay palabra clave pero el comentario es un
pedido genérico («info», «costos»), se usa el programa asociado a la publicación o se pregunta
sobre qué quiere consultar. Cualquier otro comentario (felicitaciones, debates) no abre nada.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

# Un comentario más largo es una opinión o un debate, no un pedido: no se interpreta.
MAX_PALABRAS_COMENTARIO = 12

# Pedidos genéricos que, sin palabra clave, justifican abrir una conversación.
PEDIDOS_DE_PRECIO = (
    "costo", "costos", "precio", "precios", "valor", "arancel", "aranceles", "cuanto sale",
    "cuanto cuesta",
)
PEDIDOS_GENERICOS = (
    "info", "informacion", "mas info", "mas informacion", "quiero info", "quiero informacion",
    *PEDIDOS_DE_PRECIO, "requisitos", "inscripcion", "inscripciones", "como me inscribo",
    "me interesa", "interesado", "interesada",
    "informes", "informar", "informarme", "mas datos", "quiero saber",
    "por privado", "mensaje privado", "mensaje directo", "dm", "md",
)


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, emojis ni signos: «¡GÉNERO!» → «genero»."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn"
    )
    limpio = re.sub(r"[^a-z0-9ñ\s]", " ", sin_tildes)
    return " ".join(limpio.split())


def _contiene(tokens: list[str], frase: str) -> bool:
    """La frase aparece completa y en orden, palabra por palabra (no como fragmento)."""
    buscada = frase.split()
    if not buscada:
        return False
    n = len(buscada)
    return any(tokens[i : i + n] == buscada for i in range(len(tokens) - n + 1))


def vale_la_pena_moderar(texto: str) -> bool:
    """Falso si no hay nada que evaluar: solo emojis o signos, o un pedido simple («info», «me interesa»)."""
    tokens = normalizar(texto).split()
    if not tokens or not any(c.isalpha() for c in "".join(tokens)):
        return False
    return not (len(tokens) <= 4 and any(_contiene(tokens, p) for p in PEDIDOS_GENERICOS))


_INTERROGATIVAS = frozenset((
    "como", "cuando", "donde", "cuanto", "cuanta", "cuantos", "cuantas", "quien", "quienes", "cual", "cuales",
    "puedo", "podemos", "pueden", "hay", "existe", "aceptan", "tiene", "tienen",
))


def es_pregunta(texto: str) -> bool:
    """Una duda concreta: lleva «?» o abre con una palabra interrogativa («¿Podemos participar de otro país?»)."""
    tokens = normalizar(texto).split()
    return bool(tokens) and ("?" in texto or tokens[0] in _INTERROGATIVAS or tokens[:2] == ["se", "puede"])


@dataclass(frozen=True)
class Disparador:
    """Palabras que, comentadas, activan una respuesta del catálogo.

    `palabras` vacías + `publicacion` = programa por defecto de esa publicación (responde a los
    pedidos genéricos). `publicacion` vacía = vale para todas las publicaciones.
    """

    id: str
    palabras: tuple[str, ...]
    respuesta: str  # nombre de la respuesta del catálogo, p. ej. «ficha_programa»
    parametros: dict = field(default_factory=dict)
    publicacion: str = ""
    activo: bool = True


@dataclass(frozen=True)
class Decision:
    accion: Literal["responder", "aclarar", "ignorar"]
    disparador: Disparador | None = None
    pedido_generico: bool = False


def resolver(texto: str, publicacion: str, disparadores: list[Disparador]) -> Decision:
    tokens = normalizar(texto).split()
    if not tokens or len(tokens) > MAX_PALABRAS_COMENTARIO:
        return Decision("ignorar")

    vigentes = [d for d in disparadores if d.activo and d.publicacion in ("", publicacion)]

    # (¿es de esta publicación?, palabras de la frase): gana lo más específico.
    coincidencias: list[tuple[tuple[bool, int], Disparador]] = []
    for d in vigentes:
        mejor = max(
            (len(normalizar(p).split()) for p in d.palabras if _contiene(tokens, normalizar(p))),
            default=0,
        )
        if mejor:
            coincidencias.append(((d.publicacion == publicacion != "", mejor), d))
    if coincidencias:
        tope = max(rango for rango, _ in coincidencias)
        ganadores = [d for rango, d in coincidencias if rango == tope]
        destinos = {(d.respuesta, repr(sorted(d.parametros.items()))) for d in ganadores}
        if len(destinos) > 1:
            return Decision("aclarar")
        return Decision("responder", ganadores[0])

    if any(_contiene(tokens, p) for p in PEDIDOS_GENERICOS):
        por_defecto = [d for d in vigentes if not d.palabras and d.publicacion == publicacion != ""]
        if por_defecto:
            return Decision("responder", por_defecto[0])
        return Decision("aclarar", pedido_generico=True)

    return Decision("ignorar")
