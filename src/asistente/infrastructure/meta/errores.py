"""Fallas de la API Graph: excepción común, código corto sin datos personales y qué hacer en cada caso."""

import re

import httpx

from asistente.infrastructure.meta.models import ResultadoEnvio

TOKEN, PERMISO, LIMITE, PLAZO, SIN_RESPUESTA = "token", "permiso", "limite", "plazo", "sin_respuesta"

# Textos cortos: junto con el resto del mensaje entran en la ventana de Telegram (190 caracteres).
_QUE_HACER = {
    TOKEN: "El token venció o fue revocado: cargá otro en el panel.",
    PERMISO: "Al token le falta un permiso, o quien lo generó no puede moderar la cuenta.",
    LIMITE: "Meta frenó los pedidos por exceso: probá más tarde.",
    PLAZO: "Pasó el plazo que da Meta para escribirle a esa persona.",
    SIN_RESPUESTA: "Meta no confirmó el resultado.",
}
_CODIGO = re.compile(r"http_(\d{3})(?::(\d+))?")


class ErrorMeta(Exception):
    """Meta no aceptó o no confirmó un pedido. `rechazo`: respondió que no, así que seguro no se aplicó."""

    def __init__(self, codigo: str, rechazo: bool = False) -> None:
        super().__init__(codigo)
        self.codigo, self.rechazo = codigo, rechazo

    @property
    def resultado(self) -> ResultadoEnvio:
        return ResultadoEnvio("rechazada" if self.rechazo else "incierta", codigo=self.codigo)


def _es_de_acceso(numero: int) -> bool:
    return numero == 190 or 200 <= numero <= 299


def codigo_de(respuesta: httpx.Response) -> str:
    """«http_403:200». Prefiere el subcódigo, salvo en fallas de acceso, donde el código es el que dice qué pasa."""
    base = f"http_{respuesta.status_code}"
    try:
        error = respuesta.json()["error"]
        candidatos = [n for n in (error.get("code"), error.get("error_subcode")) if type(n) is int and n]
    except Exception:  # cuerpo que no es JSON o con otra forma
        return base
    if not candidatos:
        return base
    return f"{base}:{candidatos[0] if _es_de_acceso(candidatos[0]) else candidatos[-1]}"


def tipo_de(codigo: str) -> str:
    """Tipo de falla de un código corto; vacío si no dice nada útil."""
    if codigo in ("timeout", "error_transporte", "error_local") or codigo.startswith("2xx_"):
        return SIN_RESPUESTA
    partes = _CODIGO.fullmatch(codigo)
    if partes is None:
        return ""
    http, numero = int(partes[1]), int(partes[2] or 0)
    if numero in (2018278, 2534022):
        return PLAZO
    if http == 429 or numero in (4, 17, 32, 613):
        return LIMITE
    if numero == 10 or 200 <= numero <= 299:
        return PERMISO
    if http == 401 or numero == 190:
        return TOKEN
    return SIN_RESPUESTA if http >= 500 else ""


def explicar(codigo: str) -> str:
    return _QUE_HACER.get(tipo_de(codigo), "")
