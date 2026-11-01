"""Atribución de los enlaces de carta: la decide el adaptador del medio, no el núcleo.

El núcleo entrega la carta sin parámetros de campaña; cada interfaz decora su respuesta con
`atribuir_respuesta` antes de presentarla. Convención UTM del asistente: fuente = origen,
medio = dm, campaña = asistente_ia (confirmarla con quien lee las métricas).
"""

from dataclasses import replace
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from asistente.application.respuesta import Opcion, Respuesta


def _es_carta(url: str) -> bool:
    return urlsplit(url).path.rstrip("/").endswith("/carta")


def carta_con_utm(url_carta: str, origen: str) -> str:
    """Agrega la atribución a un enlace de carta; conserva los parámetros que ya traiga."""
    partes = urlsplit(url_carta)
    consulta = dict(parse_qsl(partes.query))
    consulta |= {
        "utm_source": origen,
        "utm_medium": "dm",
        "utm_campaign": "asistente_ia",
        "utm_content": "carta",
    }
    return urlunsplit((partes.scheme, partes.netloc, partes.path, urlencode(consulta), ""))


def atribuir_respuesta(respuesta: Respuesta, origen: str) -> Respuesta:
    """Atribuye solo los enlaces de carta (en el texto y en `Opcion.url`); no toca otros."""
    texto = respuesta.texto
    for url in {o.url for o in respuesta.opciones if o.url and _es_carta(o.url)}:
        texto = texto.replace(url, carta_con_utm(url, origen))
    opciones = tuple(
        _atribuir_opcion(o, origen) for o in respuesta.opciones
    )
    return replace(respuesta, texto=texto, opciones=opciones)


def _atribuir_opcion(opcion: Opcion, origen: str) -> Opcion:
    if opcion.url and _es_carta(opcion.url):
        return replace(opcion, url=carta_con_utm(opcion.url, origen))
    return opcion
