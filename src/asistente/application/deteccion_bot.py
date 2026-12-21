"""Indicios de que del otro lado de un chat hay otro bot y no una persona.

Las funciones son puras. El estado de cada conversación vive en memoria, acotado y con expiración, y guarda
solo huellas cortas de los mensajes (hashes de palabras), nunca los textos. Un reinicio lo olvida: el silencio
ya decidido se guarda aparte, en la base.

Una señal débil sola no silencia. Se silencia con la señal fuerte (nos devuelve nuestro propio texto) o con
dos señales distintas.
"""

import re
import zlib
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from asistente.application.heuristicas import es_trivial
from asistente.domain.comentarios import normalizar

SENALES_BOT = {
    "rapida": "contesta en segundos con textos largos",
    "repite": "repite el mismo texto",
    "eco": "devuelve nuestro propio texto",
    "menu": "usa un menú de bot",
    "automatica": "manda respuestas automáticas",
    "ritmo": "manda mensajes a un ritmo constante",
}

VENTANA = timedelta(minutes=10)
_RAPIDA_SEGUNDOS = 3.0
_RAPIDA_MIN_CARACTERES = 40
_RAPIDA_MIN_PALABRAS = 6
_REPETICIONES = 3
_SIMILITUD = 0.8
_TAMANO_ECO = 5  # palabras por trozo
_COINCIDENCIAS_ECO = 4  # trozos seguidos en común = 8 palabras iguales a las nuestras
_RITMO_MENSAJES = 6
_RITMO_MAX_INTERVALO = 60.0
_RITMO_VARIACION = 0.25
_MAX_PALABRAS_HUELLA = 60
_MAX_CONVERSACIONES = 1024

VERBOS_SOLICITUD = frozenset({
    "quiero", "quisiera", "necesito", "solicito", "consulto", "consultar", "consulta",
    "pregunto", "preguntar", "pregunta", "busco", "averiguar", "tienen", "tiene",
    "hay", "pasan", "pasame", "pueden", "podrian", "queria", "duda", "dudas",
})
INTERROGATIVOS = frozenset({
    "cuando", "donde", "como", "cual", "cuales", "cuanto", "cuantos", "cuanta", "cuantas",
})
FRASES_RESPUESTA_AUTOMATICA = (
    "en este momento no estamos disponibles",
    "no estamos disponibles",
    "fuera de horario",
    "nuestro horario de atencion",
    "te responderemos a la brevedad",
    "responderemos a la brevedad",
    "nos pondremos en contacto",
    "dejanos tu mensaje",
    "deja tu mensaje",
    "deje su mensaje",
    "mensaje automatico",
    "respuesta automatica",
    "en breve te respondemos",
    "en breve nos comunicamos",
)
# En primera persona: «¿esto es un chatbot?» lo escribe una persona que pide atención humana.
_FRASES_MENU = (
    "soy un asistente virtual", "soy el asistente virtual", "soy tu asistente virtual", "soy un chatbot",
    "soy un bot", "soy un robot", "soy un asistente automatico",
)
_ENVIO_PARTES = timedelta(seconds=10)  # las partes de una misma respuesta salen en segundos
_TECLADO_EMOJI = re.compile("[0-9]\ufe0f?\u20e3")
_ORDEN_MENU = re.compile(r"\b(?:escrib|presion|marc|digit|envi|toc|selecciona|elegi)\w* (?:el |la )?(?:numero |opcion )?[0-9]+ para\b")
_OPCION_NUMERADA = re.compile(r"\bopcion [0-9]+\b")


def contiene_frase(tokens: list[str], frase: str) -> bool:
    buscada = frase.split()
    n = len(buscada)
    return bool(n) and any(tokens[i : i + n] == buscada for i in range(len(tokens) - n + 1))


def es_respuesta_automatica(texto: str) -> bool:
    """Detecta respuestas automáticas de otras cuentas sin silenciar consultas humanas genuinas."""
    limpio = texto.strip()
    if not limpio or "?" in limpio or "¿" in limpio:
        return False
    tokens = normalizar(limpio).split()
    if not tokens:
        return False
    if any(t in VERBOS_SOLICITUD or t in INTERROGATIVOS for t in tokens):
        return False
    return any(contiene_frase(tokens, frase) for frase in FRASES_RESPUESTA_AUTOMATICA)


def _huella(tokens: list[str]) -> frozenset[int]:
    return frozenset(zlib.crc32(t.encode("utf-8")) for t in tokens[:_MAX_PALABRAS_HUELLA])


def _trozos(tokens: list[str]) -> frozenset[int]:
    return frozenset(
        zlib.crc32(" ".join(tokens[i : i + _TAMANO_ECO]).encode("utf-8"))
        for i in range(max(0, min(len(tokens), _MAX_PALABRAS_HUELLA) - _TAMANO_ECO + 1))
    )


def _similares(a: frozenset[int], b: frozenset[int]) -> bool:
    return bool(a and b) and len(a & b) / len(a | b) >= _SIMILITUD


def _es_menu(texto: str, tokens: list[str]) -> bool:
    normalizado = " ".join(tokens)
    return (
        len(_TECLADO_EMOJI.findall(texto)) >= 2
        or bool(_ORDEN_MENU.search(normalizado))
        or len(_OPCION_NUMERADA.findall(normalizado)) >= 2
        or "?" not in texto and "¿" not in texto and any(contiene_frase(tokens, f) for f in _FRASES_MENU)
    )


def debe_silenciar(senales: tuple[str, ...]) -> bool:
    return "eco" in senales or len(senales) >= 2


def describir(senales: list[str] | tuple[str, ...]) -> str:
    return ", ".join(SENALES_BOT[s] for s in senales if s in SENALES_BOT)


@dataclass(frozen=True)
class _Observacion:
    momento: datetime
    huella: frozenset[int]
    rapida: bool
    menu: bool
    automatica: bool


@dataclass
class _Conversacion:
    observaciones: deque[_Observacion] = field(default_factory=lambda: deque(maxlen=_RITMO_MENSAJES))
    envio: datetime | None = None
    eco: frozenset[int] = frozenset()
    visto: datetime | None = None


def _ritmo_constante(observaciones: list[_Observacion]) -> bool:
    if len(observaciones) < _RITMO_MENSAJES:
        return False
    momentos = [o.momento for o in observaciones[-_RITMO_MENSAJES:]]
    intervalos = [(b - a).total_seconds() for a, b in zip(momentos, momentos[1:], strict=False)]
    media = sum(intervalos) / len(intervalos)
    return 0 < media <= _RITMO_MAX_INTERVALO and max(intervalos) - min(intervalos) <= _RITMO_VARIACION * media


class DetectorBots:
    """Memoria acotada de lo que hizo cada conversación en los últimos minutos."""

    def __init__(self, max_conversaciones: int = _MAX_CONVERSACIONES) -> None:
        self._max = max_conversaciones
        self._conversaciones: OrderedDict[str, _Conversacion] = OrderedDict()

    def _de(self, conversacion: str, momento: datetime) -> _Conversacion:
        estado = self._conversaciones.get(conversacion)
        if estado is None:
            while self._conversaciones and (
                len(self._conversaciones) >= self._max
                or (v := next(iter(self._conversaciones.values())).visto) is not None and momento - v > VENTANA
            ):
                self._conversaciones.popitem(last=False)
            estado = self._conversaciones[conversacion] = _Conversacion()
        self._conversaciones.move_to_end(conversacion)
        estado.visto = momento
        return estado

    def registrar_envio(self, conversacion: str, texto: str, momento: datetime) -> None:
        """Anota cuándo le contestamos y una huella de lo que dijimos, para reconocer su eco."""
        estado = self._de(conversacion, momento)
        trozos = _trozos(normalizar(texto).split())
        # Una respuesta sale en varias partes (texto y lista): el eco puede venir de cualquiera.
        misma = estado.envio is not None and momento - estado.envio < _ENVIO_PARTES
        estado.eco = (estado.eco | trozos) if misma else (trozos or estado.eco)
        estado.envio = momento

    def evaluar(self, conversacion: str, texto: str, momento: datetime) -> tuple[str, ...]:
        """Anota el mensaje recibido (`momento` = cuándo lo escribieron) y devuelve las señales de bot vigentes."""
        if es_trivial(texto):
            return ()  # un saludo o un gracias repetido no dice nada de quién escribe
        tokens = normalizar(texto).split()
        if not tokens:
            return ()
        estado = self._de(conversacion, momento)
        while estado.observaciones and momento - estado.observaciones[0].momento > VENTANA:
            estado.observaciones.popleft()
        demora = (momento - estado.envio).total_seconds() if estado.envio else None
        rapida = (
            demora is not None and 0.0 <= demora < _RAPIDA_SEGUNDOS
            and len(texto.strip()) >= _RAPIDA_MIN_CARACTERES and len(tokens) >= _RAPIDA_MIN_PALABRAS
        )
        actual = _Observacion(
            momento, _huella(tokens), rapida, _es_menu(texto, tokens), es_respuesta_automatica(texto),
        )
        estado.observaciones.append(actual)
        previas = list(estado.observaciones)
        senales = []
        if sum(o.rapida for o in previas) >= 2:
            senales.append("rapida")
        if sum(_similares(o.huella, actual.huella) for o in previas) >= _REPETICIONES:
            senales.append("repite")
        if len(tokens) >= 2 * _TAMANO_ECO - 2 and len(_trozos(tokens) & estado.eco) >= _COINCIDENCIAS_ECO:
            senales.append("eco")
        if any(o.menu for o in previas):
            senales.append("menu")
        if any(o.automatica for o in previas):
            senales.append("automatica")
        if _ritmo_constante(previas):
            senales.append("ritmo")
        return tuple(senales)

    def olvidar(self, conversacion: str) -> None:
        self._conversaciones.pop(conversacion, None)
