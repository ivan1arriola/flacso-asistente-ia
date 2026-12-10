"""Verificación determinista de una respuesta redactada por la IA.

Compara el texto generado con los datos que se le dieron: enlaces, correos y cifras deben salir de
esos datos, y no se admiten montos de aranceles. No detecta paráfrasis incorrectas ni omisiones (DC-04): eso se
mide con evaluaciones, no acá.
"""

import re
from datetime import date

from asistente.application.respuestas.vistas import URL_FORMAS_DE_PAGO, contiene_arancel

LARGO_MAXIMO = 1000

_URL = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]\"']+", re.IGNORECASE)
_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_DIGITOS = re.compile(r"\d+")


def _sin_puntuacion_final(valor: str) -> str:
    return valor.rstrip(".,;:!?")


def motivo_rechazo(texto: str, datos: str, hoy: date) -> str | None:
    """None si el texto se puede enviar; si no, el motivo (para el registro, sin datos personales)."""
    if not texto.strip():
        return "vacia"
    if len(texto) > LARGO_MAXIMO:
        return "largo"
    if contiene_arancel(texto):  # la misma regla que filtra los montos en las vistas
        return "monto"
    # La página de formas de pago es fija: el prompt la da para cualquier pregunta sobre pagos.
    if any(_sin_puntuacion_final(url) not in f"{datos} {URL_FORMAS_DE_PAGO}" for url in _URL.findall(texto)):
        return "enlace"
    datos_min = datos.lower()
    if any(_sin_puntuacion_final(c).lower() not in datos_min for c in _CORREO.findall(texto)):
        return "correo"
    # Toda cifra (fechas, horas, créditos, teléfonos) debe estar en los datos o ser parte de la fecha de hoy.
    hoy_partes = {str(hoy.year), str(hoy.month), f"{hoy.month:02d}", str(hoy.day), f"{hoy.day:02d}"}
    permitidas = set(_DIGITOS.findall(datos)) | hoy_partes
    if any(c not in permitidas for c in _DIGITOS.findall(texto)):
        return "cifra"
    return None
