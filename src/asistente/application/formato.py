"""Formato para mensajes directos (DM) de Instagram y Messenger.

Ahí no se renderiza Markdown y cada mensaje tiene un tope de largo. El modelo recibe la
instrucción de escribir en texto plano, pero esto lo garantiza el código.
"""

import re

_ENLACE = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_NEGRITA = re.compile(r"(\*\*|__)(.+?)\1", re.DOTALL)
_CURSIVA = re.compile(r"(?<![\*\w])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\*\w])")
_TITULO = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_VINETA = re.compile(r"^\s*[\*•]\s+", re.MULTILINE)
_SEPARADORES = (
    ("\n\n", "\n\n"),
    ("\n", "\n"),
    (r"(?<=[.!?])\s+", " "),
    (r"\s+", " "),
)


def a_texto_plano(texto: str) -> str:
    """Quita el Markdown: enlaces como «texto: URL», sin negritas, títulos ni viñetas con *."""

    def enlace(m: re.Match[str]) -> str:
        etiqueta, url = m.group(1).strip(), m.group(2)
        return url if etiqueta.rstrip("/") == url.rstrip("/") else f"{etiqueta}: {url}"

    texto = _ENLACE.sub(enlace, texto)
    texto = _NEGRITA.sub(r"\2", texto)
    texto = _CURSIVA.sub(r"\1", texto)
    texto = _TITULO.sub("", texto)
    texto = _VINETA.sub("- ", texto)
    texto = texto.replace("`", "")
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def dividir_mensajes(texto: str, limite: int) -> list[str]:
    """Parte el texto en mensajes de hasta `limite` caracteres, sin cortar palabras ni enlaces."""
    if len(texto) <= limite:
        return [texto]
    for patron, union in _SEPARADORES:
        partes = re.split(patron, texto)
        if len(partes) > 1:
            break
    else:
        return [texto[i : i + limite] for i in range(0, len(texto), limite)]

    mensajes: list[str] = []
    actual = ""
    for parte in partes:
        candidato = f"{actual}{union}{parte}" if actual else parte
        if len(candidato) <= limite:
            actual = candidato
            continue
        if actual:
            mensajes.append(actual)
        if len(parte) > limite:
            mensajes.extend(dividir_mensajes(parte, limite))
            actual = ""
        else:
            actual = parte
    if actual:
        mensajes.append(actual)
    return mensajes


_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TELEFONO = re.compile(r"\+?\(?\d[\d\s().-]{6,}\d")


def enmascarar_datos_personales(texto: str) -> str:
    """Reemplaza correos y teléfonos por una marca, para lo que se guarda en el historial.

    Un número de 9 dígitos o más es un teléfono; fechas y cantidades comunes no se tocan.
    """

    def telefono(m: re.Match[str]) -> str:
        return "(teléfono)" if sum(c.isdigit() for c in m.group()) >= 9 else m.group()

    return _TELEFONO.sub(telefono, _CORREO.sub("(correo)", texto))

