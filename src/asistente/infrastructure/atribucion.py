"""Origen de una conversación, como dato externo al núcleo.

El adaptador de entrada (consola, Meta...) declara el origen con `contexto_origen` mientras
atiende un mensaje; los adaptadores de salida que necesitan atribuir (p. ej. el registro de
consultas de WordPress) lo leen con `obtener_origen`. El núcleo no lo importa ni lo deriva
de la clave de conversación.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

ORIGEN_POR_DEFECTO = "consola"

_origen: ContextVar[str] = ContextVar("origen_conversacion", default=ORIGEN_POR_DEFECTO)


def obtener_origen() -> str:
    return _origen.get()


@contextmanager
def contexto_origen(origen: str) -> Iterator[None]:
    token = _origen.set(origen)
    try:
        yield
    finally:
        _origen.reset(token)


# Anuncio de pago de la conversación (dato opcional de Meta): lo declara el adaptador y lo lee el registro.
_anuncio: ContextVar[dict[str, str] | None] = ContextVar("anuncio_conversacion", default=None)


def obtener_anuncio() -> dict[str, str] | None:
    return _anuncio.get()


@contextmanager
def contexto_anuncio(anuncio: dict[str, str] | None) -> Iterator[None]:
    token = _anuncio.set(anuncio)
    try:
        yield
    finally:
        _anuncio.reset(token)
