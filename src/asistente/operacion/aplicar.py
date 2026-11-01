"""Aplicar los cambios pendientes a la configuración activa.

Orden, pensado para que un cambio malo no llegue nunca al servicio:

    verifica la huella ─▶ valida con Settings ─▶ prueba Gemini ─▶ respalda el .env
        ─▶ escribe ─▶ recrea SOLO la API ─▶ comprueba salud ─▶ (si falla: restaura y recrea)

Todo lo que toca el mundo real (Gemini, Docker, la salud del servicio) está detrás de `Entorno`,
así el flujo completo se prueba sin red ni contenedores. Ningún mensaje incluye valores.
"""

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal, Protocol

from asistente.operacion.archivo_env import ArchivoEnv, escribir_atomico
from asistente.operacion.pendiente import Pendiente
from asistente.operacion.variables import (
    VARIABLES,
    ErrorConfiguracion,
    validar_con_settings,
)


class ErrorSonda(Exception):
    """Gemini rechazó la configuración. El mensaje no incluye la clave."""


class ErrorServicio(Exception):
    """No se pudo recrear el servicio."""


class Entorno(Protocol):
    """Lo que `aplicar` necesita del mundo real. Las pruebas lo reemplazan por un doble."""

    def sonda_gemini(self, clave: str, modelo: str, nivel: str) -> None: ...

    def recrear(self) -> None: ...

    def esta_sano(self) -> bool: ...

    def ahora(self) -> datetime: ...

    def usuario(self) -> str: ...


@dataclass(frozen=True)
class Resultado:
    estado: Literal["aplicado", "revertido", "rechazado"]
    mensaje: str
    claves: tuple[str, ...] = ()


def aplicar(
    ruta_env: Path,
    huella_esperada: str,
    entorno: Entorno,
    omitir_sonda: bool = False,
    conservar_respaldos: int = 5,
    recrear: bool = True,
    avisar: Callable[[str], None] = print,
) -> Resultado:
    pendiente = Pendiente(ruta_env)
    candado = ruta_env.with_name(ruta_env.name + ".lock")
    try:
        descriptor = os.open(candado, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return Resultado("rechazado", "Hay otra aplicación en curso. Si no hay ninguna, borrá " + candado.name + ".")
    os.close(descriptor)
    try:
        return _aplicar(ruta_env, pendiente, huella_esperada, entorno, omitir_sonda, conservar_respaldos, recrear, avisar)
    finally:
        candado.unlink(missing_ok=True)


def _aplicar(ruta_env, pendiente, huella_esperada, entorno, omitir_sonda, conservar, recrear, avisar) -> Resultado:
    # 1. Solo se aplica lo que se revisó.
    try:
        cambios = pendiente.leer()
        if not cambios:
            return Resultado("rechazado", "No hay cambios pendientes.")
        if pendiente.huella() != huella_esperada:
            return Resultado("rechazado", "El pendiente cambió desde que lo revisaste. Volvé a correr «show».")
        original = ruta_env.read_bytes()  # el respaldo y la reversión usan los bytes exactos
        activo = ArchivoEnv.leer(ruta_env)
        candidato = activo.con_cambios(cambios)
        final = candidato.valores()
        # 2. Mismas reglas que el servicio.
        validar_con_settings(final)
    except ErrorConfiguracion as error:
        return Resultado("rechazado", str(error))

    # 3. Gemini tiene que aceptar lo que se va a aplicar (la salud del servicio no lo comprueba).
    if not omitir_sonda:
        avisar("Probando Gemini con la configuración nueva…")
        try:
            clave = final.get("GEMINI_API_KEY", "")
            nivel = final.get("GEMINI_THINKING_LEVEL", "minimal")
            for modelo in filter(None, (final.get("GEMINI_MODEL", ""), final.get("GEMINI_FALLBACK_MODEL", ""))):
                entorno.sonda_gemini(clave, modelo, nivel)
        except ErrorSonda as error:
            return Resultado("rechazado", f"Gemini no aceptó la configuración ({error}). No se cambió nada.")

    # 4-5. Respaldo y escritura atómica.
    respaldo = ruta_env.with_name(f"{ruta_env.name}.bak.{entorno.ahora():%Y%m%dT%H%M%S}")
    escribir_atomico(respaldo, original)
    escribir_atomico(ruta_env, candidato.texto())
    _podar(ruta_env, conservar)
    claves = tuple(cambios)

    if not recrear:
        pendiente.descartar()
        _registrar(ruta_env, entorno, "aplicado sin reinicio", claves, huella_esperada)
        return Resultado("aplicado", "Configuración escrita. Falta recrear el servicio a mano.", claves)

    # 6-7. Recrear solo la API y comprobar que vive; si no, volver atrás.
    avisar("Recreando el servicio…")
    try:
        entorno.recrear()
        sano = entorno.esta_sano()
        motivo = "el servicio no respondió a tiempo"
    except ErrorServicio as error:
        sano, motivo = False, str(error)
    if sano:
        pendiente.descartar()
        _registrar(ruta_env, entorno, "aplicado", claves, huella_esperada)
        return Resultado("aplicado", "Cambios aplicados y servicio sano.", claves)

    avisar(f"Falló ({motivo}). Restaurando la configuración anterior…")
    escribir_atomico(ruta_env, original)
    try:
        entorno.recrear()
        recuperado = entorno.esta_sano()
    except ErrorServicio:
        recuperado = False
    _registrar(ruta_env, entorno, "revertido" if recuperado else "REVERSIÓN FALLIDA", claves, huella_esperada)
    if recuperado:
        return Resultado("revertido", f"Se revirtió: {motivo}. El pendiente sigue guardado.", claves)
    return Resultado(
        "revertido",
        f"ATENCIÓN: {motivo} y la reversión tampoco levantó el servicio. Revisalo a mano; "
        f"el respaldo está en {respaldo.name}.",
        claves,
    )


def _podar(ruta_env: Path, conservar: int) -> None:
    """Deja solo los últimos respaldos: guardan claves viejas, no conviene acumularlos."""
    respaldos = sorted(ruta_env.parent.glob(f"{ruta_env.name}.bak.*"))
    for viejo in respaldos[: max(0, len(respaldos) - conservar)]:
        viejo.unlink(missing_ok=True)


def _registrar(ruta_env: Path, entorno: Entorno, resultado: str, claves: tuple[str, ...], huella: str) -> None:
    """Quién cambió qué y cuándo. Solo nombres de variables: nunca valores."""
    bitacora = ruta_env.with_name(ruta_env.name + ".cambios.log")
    linea = f"{entorno.ahora():%Y-%m-%d %H:%M:%S} {entorno.usuario()} {resultado} [{', '.join(claves)}] huella={huella}\n"
    descriptor = os.open(bitacora, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as f:
        f.write(linea)


__all__ = ["Entorno", "ErrorServicio", "ErrorSonda", "Resultado", "aplicar", "VARIABLES"]
