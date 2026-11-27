"""`asistente-config`: ver el estado y cambiar la configuración de Gemini por SSH.

    asistente-config status                 estado efectivo, sin secretos
    asistente-config set --modelo X ...     prepara cambios (no toca nada activo)
    asistente-config show                   qué cambiaría, con la huella de lo revisado
    asistente-config apply <huella>         valida, respalda, aplica, recrea la API y comprueba
    asistente-config descartar              borra lo pendiente

Solo se pueden cambiar 4 variables de Gemini (ver `variables.py`). Nunca se muestra una clave
completa: solo sus últimos 4 caracteres.
"""

import argparse
import asyncio
import getpass
import os
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from asistente.operacion.aplicar import Entorno, ErrorServicio, ErrorSonda, aplicar
from asistente.operacion.archivo_env import ArchivoEnv
from asistente.operacion.pendiente import Pendiente
from asistente.operacion.variables import (
    NIVELES_RAZONAMIENTO,
    VARIABLES,
    ErrorConfiguracion,
    enmascarar,
    validar_cambios,
    validar_con_settings,
)


class EntornoReal:
    """Gemini, Docker Compose y la salud del servicio de verdad."""

    def __init__(self, directorio: Path, servicio: str, perfil: str, url: str, espera: float) -> None:
        self._directorio = directorio
        self._servicio = servicio
        self._perfil = perfil
        self._url = url.rstrip("/")
        self._espera = espera

    def sonda_gemini(self, clave: str, modelo: str, nivel: str) -> None:
        from asistente.application.llm import Message
        from asistente.infrastructure.gemini.client import GeminiClient

        async def probar() -> None:
            cliente = GeminiClient(clave, modelo, nivel)
            try:
                await cliente.generate(
                    [Message(role="user", text="Respondé solo: ok")], "Respondé solo con la palabra ok.", []
                )
            finally:
                await cliente.close()

        try:
            asyncio.run(asyncio.wait_for(probar(), timeout=120))
        except Exception as error:
            # Solo el tipo de error y el código HTTP: el texto de un error podría incluir la clave.
            codigo = getattr(error, "code", None)
            raise ErrorSonda(f"{modelo}: HTTP {codigo}" if codigo else f"{modelo}: {type(error).__name__}") from None

    def recrear(self) -> None:
        orden = ["docker", "compose", "--profile", self._perfil, "up", "-d", "--no-deps", "--force-recreate", self._servicio]
        try:
            resultado = subprocess.run(orden, cwd=self._directorio, capture_output=True, timeout=300)
        except FileNotFoundError:
            raise ErrorServicio("no se encontró el comando docker") from None
        except subprocess.TimeoutExpired:
            raise ErrorServicio("docker compose tardó demasiado") from None
        if resultado.returncode != 0:
            raise ErrorServicio(f"docker compose terminó con código {resultado.returncode}")

    def esta_sano(self) -> bool:
        limite = time.monotonic() + self._espera
        while time.monotonic() < limite:
            try:
                r = httpx.get(self._url + "/health", timeout=3)
                if r.status_code == 200 and r.json().get("status") == "ok":
                    return True
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(2)
        return False

    def ahora(self) -> datetime:
        return datetime.now()

    def usuario(self) -> str:
        return getpass.getuser()


def _servicio(base: str, obtener: Callable[..., httpx.Response]) -> list[str]:
    """Qué responde el servicio. `/ready` con 503 «desactivada» es normal si Meta está apagado."""
    base = base.rstrip("/")
    try:
        salud = obtener(base + "/health", timeout=3)
    except httpx.HTTPError:
        return [f"  No responde en {base}."]
    lineas = [f"  /health: {'ok' if salud.status_code == 200 else salud.status_code}"]
    try:
        lista = obtener(base + "/ready", timeout=3)
    except httpx.HTTPError:
        return lineas
    if lista.status_code == 200:
        lineas.append("  /ready: lista")
    else:
        detalle = ""
        try:
            detalle = str(lista.json().get("detail", ""))
        except ValueError:
            pass
        esperado = " (esperado: Meta está desactivado)" if "desactivada" in detalle else ""
        lineas.append(f"  /ready: {lista.status_code} {detalle}{esperado}".rstrip())
    return lineas


def _estado(ruta_env: Path, url: str, salida: Callable[[str], None], obtener: Callable[..., httpx.Response]) -> None:
    from pydantic import ValidationError

    from asistente.config import Settings

    salida(f"Configuración del archivo {ruta_env.name} (la que tomará el servicio al recrearse):")
    try:
        s = Settings(_env_file=ruta_env)
    except ValidationError as error:
        campos = sorted({str(e["loc"][0]).upper() for e in error.errors() if e["loc"]})
        salida("  El archivo tiene valores inválidos en: " + ", ".join(campos))
    else:
        clave = s.gemini_api_key.get_secret_value()
        salida(f"  Gemini: clave {'configurada (' + enmascarar(clave, True) + ')' if clave else 'FALTA'}")
        salida(f"          modelo: {s.gemini_model} | respaldo: {s.gemini_fallback_model or 'ninguno'} | razonamiento: {s.gemini_thinking_level}")
        salida("  Consultas a WordPress: " + ("registro real activo" if s.flacso_inquiries_token.get_secret_value() else "modo prueba (no se registra nada)"))
        base = urlsplit(s.database_url).scheme if s.database_url else ""
        salida("  Base de datos: " + (f"configurada ({base})" if base else "en memoria"))
        si = lambda v: "sí" if v else "no"  # noqa: E731
        salida(f"  Meta: Instagram {si(s.meta_instagram_enabled)} | Messenger {si(s.meta_messenger_enabled)} | envíos {si(s.meta_send_enabled)}")
    pendiente = Pendiente(ruta_env)
    try:
        n = len(pendiente.leer())
        salida("  Cambios pendientes: " + (f"{n} (huella {pendiente.huella()})" if n else "ninguno"))
    except ErrorConfiguracion as error:
        salida(f"  Cambios pendientes inválidos: {error}")
    salida(f"Servicio en {url}:")
    for linea in _servicio(url, obtener):
        salida(linea)


def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="asistente-config", description="Configuración de Gemini del asistente.")
    p.add_argument("--env", default=os.environ.get("ASISTENTE_ENV_FILE", ".env"), help="archivo .env (por defecto ./.env)")
    comandos = p.add_subparsers(dest="comando", required=True)

    def con_servicio(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--url", default=os.environ.get("ASISTENTE_URL", "http://127.0.0.1:8000"), help="dirección del servicio")

    con_servicio(comandos.add_parser("status", help="estado efectivo, sin secretos"))
    s = comandos.add_parser("set", help="prepara cambios (no modifica nada activo)")
    s.add_argument("--modelo")
    s.add_argument("--respaldo")
    s.add_argument("--sin-respaldo", action="store_true", help="quita el modelo de respaldo")
    s.add_argument("--razonamiento", choices=NIVELES_RAZONAMIENTO)
    s.add_argument("--clave", action="store_true", help="pide la clave por entrada oculta")
    s.add_argument("--clave-stdin", action="store_true", help="lee la clave de la entrada estándar")
    comandos.add_parser("show", help="muestra lo pendiente y su huella")
    comandos.add_parser("descartar", help="borra los cambios pendientes")
    a = comandos.add_parser("apply", help="aplica lo pendiente (valida, respalda, recrea la API, comprueba)")
    a.add_argument("huella", help="la huella que muestra «show»")
    a.add_argument("--omitir-sonda", action="store_true", help="no probar Gemini antes de aplicar")
    a.add_argument("--sin-reinicio", action="store_true", help="solo escribe el .env; recrear el servicio queda a mano")
    a.add_argument("--servicio", default=os.environ.get("ASISTENTE_SERVICIO", "meta"))
    a.add_argument("--perfil", default=os.environ.get("ASISTENTE_PERFIL", "meta"))
    a.add_argument("--directorio", default=os.environ.get("ASISTENTE_COMPOSE_DIR"), help="donde está docker-compose.yml")
    a.add_argument("--espera", type=float, default=60, help="segundos para que el servicio quede sano")
    con_servicio(a)
    return p


def main(
    argv: list[str] | None = None,
    entorno: Entorno | None = None,
    salida: Callable[[str], None] = print,
    pedir_clave: Callable[[str], str] = getpass.getpass,
    leer_entrada: Callable[[], str] = sys.stdin.readline,
    obtener: Callable[..., httpx.Response] = httpx.get,
) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
        except Exception:
            pass
    args = construir_parser().parse_args(argv)
    ruta_env = Path(args.env)
    pendiente = Pendiente(ruta_env)
    try:
        if args.comando == "status":
            _estado(ruta_env, args.url, salida, obtener)
            return 0

        if args.comando == "set":
            cambios: dict[str, str] = {}
            if args.clave and args.clave_stdin:
                raise ErrorConfiguracion("Usá --clave o --clave-stdin, no las dos.")
            if args.clave:
                cambios["GEMINI_API_KEY"] = pedir_clave("Clave de Gemini (no se muestra): ").strip()
            if args.clave_stdin:
                cambios["GEMINI_API_KEY"] = leer_entrada().strip()
            if args.modelo is not None:
                cambios["GEMINI_MODEL"] = args.modelo
            if args.respaldo is not None and args.sin_respaldo:
                raise ErrorConfiguracion("Usá --respaldo o --sin-respaldo, no los dos.")
            if args.respaldo is not None:
                cambios["GEMINI_FALLBACK_MODEL"] = args.respaldo
            if args.sin_respaldo:
                cambios["GEMINI_FALLBACK_MODEL"] = ""
            if args.razonamiento is not None:
                cambios["GEMINI_THINKING_LEVEL"] = args.razonamiento
            if not cambios:
                raise ErrorConfiguracion("No pediste ningún cambio. Variables: " + ", ".join(VARIABLES))
            validar_cambios(cambios)
            actuales = ArchivoEnv.leer(ruta_env).valores() if ruta_env.is_file() else {}
            validar_con_settings({**actuales, **pendiente.leer(), **cambios})
            pendiente.guardar(cambios)
            salida("Cambios preparados (no se aplicó nada). Revisalos con: asistente-config show")
            return 0

        if args.comando == "show":
            filas = pendiente.comparar_con_activa()
            if not filas:
                salida("No hay cambios pendientes.")
                return 0
            ancho = max(len(n) for n, _, _ in filas)
            for nombre, actual, nuevo in filas:
                salida(f"  {nombre.ljust(ancho)}  {actual}  ->  {nuevo}")
            salida(f"Huella: {pendiente.huella()}")
            salida(f"Para aplicar: asistente-config apply {pendiente.huella()}")
            return 0

        if args.comando == "descartar":
            pendiente.descartar()
            salida("Cambios pendientes descartados.")
            return 0

        # apply
        directorio = Path(args.directorio) if args.directorio else ruta_env.resolve().parent
        real = entorno or EntornoReal(directorio, args.servicio, args.perfil, args.url, args.espera)
        resultado = aplicar(
            ruta_env, args.huella, real, omitir_sonda=args.omitir_sonda, recrear=not args.sin_reinicio, avisar=salida
        )
        salida(resultado.mensaje)
        return 0 if resultado.estado == "aplicado" else 1
    except ErrorConfiguracion as error:
        salida(f"Error: {error}")
        return 1


if __name__ == "__main__":  # pragma: no cover - punto de entrada del script
    sys.exit(main())
