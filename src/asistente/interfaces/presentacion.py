"""Estrategias de presentación: cada medio sabe qué puede enviar.

El agente devuelve una `Respuesta` neutral. La estrategia del medio la convierte en los
mensajes que admite, y degrada lo que no soporta: sin botones de enlace, la URL
pasa al texto; sin respuestas rápidas, las opciones se listan en el texto.

Es la única capa que conoce los límites de cada medio. El transporte (consola hoy, Meta
después) solo traduce estos mensajes a su formato: no decide nada.

    Respuesta ──▶ Presentador del medio ──▶ [Mensaje...] ──▶ transporte del medio
"""

from dataclasses import dataclass
from typing import Protocol

from asistente.application.formato import dividir_mensajes
from asistente.application.respuesta import Opcion, Respuesta, recortar

# --- Lo que se le envía al transporte -----------------------------------------------


@dataclass(frozen=True)
class MensajeTexto:
    texto: str


@dataclass(frozen=True)
class MensajeRespuestasRapidas:
    """Texto con botones efímeros debajo; admiten solo acciones, no enlaces."""

    texto: str
    opciones: tuple[Opcion, ...]


@dataclass(frozen=True)
class MensajeBotones:
    """Plantilla de botones: acciones y/o enlaces, de pocos."""

    texto: str
    opciones: tuple[Opcion, ...]


@dataclass(frozen=True)
class MensajeLista:
    """Carrusel o lista de elementos con título, subtítulo y una acción cada uno."""

    texto: str
    elementos: tuple[Opcion, ...]


Mensaje = MensajeTexto | MensajeRespuestasRapidas | MensajeBotones | MensajeLista


# --- Qué soporta cada medio ----------------------------------------------------------


@dataclass(frozen=True)
class Capacidades:
    """Límites de un medio. Un cero significa «no lo soporta»."""

    max_caracteres: int  # por mensaje de texto
    respuestas_rapidas: int = 0  # cuántas admite
    botones: int = 0  # cuántos botones admite una plantilla de botones
    enlaces: bool = False  # si los botones pueden abrir una URL
    lista: int = 0  # elementos de un carrusel o lista
    max_boton: int = 20  # largo del texto de un botón o respuesta rápida
    max_titulo_lista: int = 80  # largo del título y subtítulo de un elemento
    max_texto_botones: int = 640  # largo del texto que acompaña a una plantilla de botones


class Presentador(Protocol):
    """Estrategia: convierte una respuesta neutral en los mensajes que el medio puede enviar."""

    def presentar(self, respuesta: Respuesta) -> list[Mensaje]: ...


def _lineas(opciones: list[Opcion]) -> str:
    """Opciones como texto, para medios (o casos) sin botones."""
    return "\n".join(
        f"{o.titulo}: {o.url}" if o.es_enlace else f"- {o.titulo}" + (f" ({o.detalle})" if o.detalle else "")
        for o in opciones
    )


def _agregar(texto: str, opciones: list[Opcion]) -> str:
    """El texto con las opciones debajo, sin repetir un enlace que el texto ya trae."""
    nuevas = [o for o in opciones if not (o.es_enlace and o.url in texto)]
    return f"{texto}\n\n{_lineas(nuevas)}" if nuevas else texto


class PresentadorTexto:
    """Medio sin botones ni listas: todo es texto, con las opciones escritas debajo."""

    def __init__(self, max_caracteres: int = 1000) -> None:
        self._max = max_caracteres

    def presentar(self, respuesta: Respuesta) -> list[Mensaje]:
        texto = respuesta.texto
        texto = _agregar(texto, list(respuesta.opciones))
        return [MensajeTexto(parte) for parte in dividir_mensajes(texto, self._max)]


class PresentadorConWidgets:
    """Medio con respuestas rápidas, plantilla de botones y/o carrusel (Messenger, Instagram).

    Elige la forma más rica que entra en sus límites y, si ninguna entra, degrada a texto.
    """

    def __init__(self, capacidades: Capacidades) -> None:
        self._c = capacidades

    def presentar(self, respuesta: Respuesta) -> list[Mensaje]:
        c = self._c
        acciones = [o for o in respuesta.opciones if not o.es_enlace]
        enlaces = [o for o in respuesta.opciones if o.es_enlace]
        texto = respuesta.texto

        # Sin botones de enlace, la URL va en el texto.
        if enlaces and not c.enlaces:
            texto = _agregar(texto, enlaces)
            enlaces = []

        partes = dividir_mensajes(texto, c.max_caracteres)
        mensajes: list[Mensaje] = [MensajeTexto(p) for p in partes[:-1]]
        mensajes += self._ultimo(partes[-1], acciones, enlaces)
        return mensajes

    def _ultimo(self, texto: str, acciones: list[Opcion], enlaces: list[Opcion]) -> list[Mensaje]:
        c = self._c
        todas = enlaces + acciones
        if not todas:
            return [MensajeTexto(texto)]

        if acciones and any(o.detalle for o in acciones) and c.lista:
            elementos = tuple(
                self._ajustar(o, c.max_titulo_lista, corto=False) for o in acciones[: c.lista]
            )
            aparte = [MensajeTexto(_lineas(enlaces))] if enlaces else []
            return [MensajeLista(texto, elementos), *aparte]

        if c.botones and len(todas) <= c.botones:
            botones = tuple(self._ajustar(o, c.max_boton) for o in todas)
            if len(texto) > c.max_texto_botones:  # no cabe junto a los botones
                return [MensajeTexto(texto), MensajeBotones("Elija una opción:", botones)]
            return [MensajeBotones(texto, botones)]

        if c.respuestas_rapidas and acciones and len(acciones) <= c.respuestas_rapidas:
            rapidas = tuple(self._ajustar(o, c.max_boton) for o in acciones)
            if enlaces:  # las respuestas rápidas no abren enlaces: van como texto
                texto = _agregar(texto, enlaces)
            partes = dividir_mensajes(texto, c.max_caracteres)
            return [
                *[MensajeTexto(p) for p in partes[:-1]],
                MensajeRespuestasRapidas(partes[-1], rapidas),
            ]

        # Nada entra: las opciones pasan a texto antes de dividir.
        return [
            MensajeTexto(p)
            for p in dividir_mensajes(_agregar(texto, todas), c.max_caracteres)
        ]

    @staticmethod
    def _ajustar(opcion: Opcion, limite: int, corto: bool = True) -> Opcion:
        """El título que se muestra, dentro del límite del medio; conserva valor y enlace."""
        return Opcion(
            recortar((opcion.corto if corto else "") or opcion.titulo, limite),
            opcion.valor or opcion.titulo,
            opcion.url,
            recortar(opcion.detalle, limite) if opcion.detalle else "",
        )


# --- Registro de medios -----------------------------------------------------------

_INSTAGRAM = Capacidades(max_caracteres=1000, respuestas_rapidas=13, botones=3, enlaces=True, lista=10)
_MESSENGER = Capacidades(max_caracteres=2000, respuestas_rapidas=13, botones=3, enlaces=True, lista=10)

PRESENTADORES: dict[str, Presentador] = {
    "instagram": PresentadorConWidgets(_INSTAGRAM),
    "messenger": PresentadorConWidgets(_MESSENGER),
    "consola": PresentadorConWidgets(_INSTAGRAM),  # la consola simula un DM de Instagram
    "texto": PresentadorTexto(),
}


def presentador_de(canal: str) -> Presentador:
    """La estrategia del medio; un medio desconocido recibe solo texto."""
    return PRESENTADORES.get(canal) or PresentadorTexto()
