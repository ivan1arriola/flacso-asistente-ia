"""Consola interactiva: primer canal del asistente.

Comandos: /estado muestra la etapa y el programa en foco; /nuevo reinicia la
conversación; /salir (o línea vacía) termina.

Simula un DM: la estrategia de presentación del canal (`presentador_de`) decide qué
mensajes se envían y la consola los dibuja; las opciones salen numeradas y escribir el
número equivale a tocarlas. `--como instagram|messenger|texto` simula otro medio (por
defecto, un DM de Instagram); `texto` es un medio sin botones ni listas.
"""

import argparse
import asyncio
import inspect
import logging
import sys
from typing import Any

from asistente.application.messages import IncomingMessage
from asistente.application.respuesta import Opcion
from asistente.config import get_settings
from asistente.container import Aplicacion, build_application
from asistente.infrastructure.atribucion import contexto_origen
from asistente.interfaces.atribucion import atribuir_respuesta
from asistente.interfaces.presentacion import (
    Mensaje,
    MensajeBotones,
    MensajeLista,
    MensajeRespuestasRapidas,
    MensajeTexto,
    Presentador,
    presentador_de,
)

ORIGEN = "consola"
SESION = "consola:local"
log = logging.getLogger(__name__)


async def _comando(app: Aplicacion, texto: str) -> bool:
    """Devuelve True si el texto era un comando y ya fue atendido."""
    if texto == "/estado":
        estado = (await app.store.load(SESION)).estado
        foco = f"{estado.foco.nombre} ({estado.foco.categoria.value})" if estado.foco else "ninguno"
        proceso = estado.informacion.etapa.value if estado.informacion else "ninguno"
        print(f"[etapa: {estado.etapa.value} | foco: {foco} | proceso de más información: {proceso}]\n")
        return True
    if texto == "/nuevo":
        from asistente.application.ports import Sesion

        await app.store.save(SESION, Sesion())
        print("[conversación reiniciada]\n")
        return True
    return False


def _dibujar(mensajes: list[Mensaje]) -> list[Opcion]:
    """Imprime los mensajes como los vería una persona en un DM; devuelve lo elegible."""
    elegibles: list[Opcion] = []
    for mensaje in mensajes:
        match mensaje:
            case MensajeTexto(texto):
                print(f"\n{texto}")
            case MensajeRespuestasRapidas(texto, opciones) | MensajeBotones(texto, opciones):
                print(f"\n{texto}\n")
                for opcion in opciones:
                    if opcion.es_enlace:
                        print(f"  [enlace] {opcion.titulo}: {opcion.url}")
                    else:
                        elegibles.append(opcion)
                        print(f"  [{len(elegibles)}] {opcion.titulo}")
            case MensajeLista(texto, elementos):
                print(f"\n{texto}\n")
                for elemento in elementos:
                    elegibles.append(elemento)
                    print(f"  {len(elegibles)}. {elemento.titulo}")
                    if elemento.detalle:
                        print(f"     {elemento.detalle}")
    if elegibles:
        print("\n  (escribí el número para elegir, o lo que quieras)")
    print()
    return elegibles


async def _loop(app: Aplicacion, presentador: Presentador) -> None:
    print("Asistente FLACSO Uruguay. /estado, /nuevo, /salir.")
    if app.modo_prueba:
        print("[modo prueba: sin FLACSO_INQUIRIES_TOKEN no se registra ni se envía nada real]")
    print()
    elegibles: list[Opcion] = []
    while True:
        texto = (await asyncio.to_thread(input, "> ")).strip()
        if not texto or texto == "/salir":
            return
        if await _comando(app, texto):
            elegibles = []
            continue
        if texto.isdigit() and 1 <= int(texto) <= len(elegibles):
            opcion = elegibles[int(texto) - 1]
            texto = opcion.texto_al_elegir
            print(f"  (elegiste: {opcion.titulo})")
        with contexto_origen(ORIGEN):
            respuesta = await app.agent.responder(
                IncomingMessage(conversation_id=SESION, user_id="local", text=texto)
            )
        respuesta = atribuir_respuesta(respuesta, ORIGEN)
        # Las opciones valen solo para el mensaje siguiente, como las respuestas rápidas de Meta.
        elegibles = _dibujar(presentador.presentar(respuesta))


async def _cerrar_aplicacion(app: Any) -> None:
    """Cierra la aplicación y sus recursos antes de destruir el event loop, sin volcar secretos."""
    cerrar_app = getattr(app, "close", None) or getattr(app, "aclose", None)
    if callable(cerrar_app):
        try:
            resultado = cerrar_app()
            if inspect.isawaitable(resultado):
                await resultado
        except Exception as exc:
            log.warning(
                "Error al cerrar aplicación %s (%s)",
                type(app).__name__,
                type(exc).__name__,
            )
        return

    vistos: set[int] = set()
    agent = getattr(app, "agent", None)
    selector = getattr(agent, "_selector", None)
    info = getattr(agent, "_informacion", None)
    registrar = getattr(info, "_registrar", None)
    candidatos = (
        getattr(app, "llm", None),
        getattr(selector, "_llm", None),
        getattr(info, "_llm", None),
        getattr(app, "api", None),
        getattr(app, "registro", None),
        getattr(registrar, "_registro", None),
        getattr(app, "store", None),
        getattr(agent, "_store", None),
    )
    for recurso in candidatos:
        if recurso is None or id(recurso) in vistos:
            continue
        vistos.add(id(recurso))
        cerrar = getattr(recurso, "close", None) or getattr(recurso, "aclose", None)
        if not callable(cerrar):
            continue
        try:
            res = cerrar()
            if inspect.isawaitable(res):
                await res
        except Exception as exc:
            log.warning(
                "Error al cerrar recurso %s (%s)",
                type(recurso).__name__,
                type(exc).__name__,
            )


async def _ejecutar(app: Aplicacion, presentador: Presentador) -> None:
    try:
        iniciar = getattr(app, "start", None)
        if callable(iniciar):
            await iniciar()
        await _loop(app, presentador)
    finally:
        await _cerrar_aplicacion(app)


def _mostrar_trazas() -> None:
    """Muestra la intención detectada y, en modo prueba, lo que se enviaría."""
    class Breve(logging.Formatter):
        """Un error se muestra en una línea; el detalle completo no va al chat."""

        def formatException(self, exc_info) -> str:  # noqa: N802
            return f"{exc_info[0].__name__}: {str(exc_info[1])[:160]}"

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(Breve("  · %(message)s"))
    for nombre in ("asistente.application.agent", "asistente.infrastructure.wordpress.consultas"):
        registro = logging.getLogger(nombre)
        registro.setLevel(logging.INFO)
        registro.addHandler(handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Consola del asistente de FLACSO Uruguay")
    parser.add_argument(
        "--como",
        choices=["instagram", "messenger", "texto"],
        default="consola",
        help="medio que se simula (por defecto, un DM de Instagram)",
    )
    presentador = presentador_de(parser.parse_args().como)
    _mostrar_trazas()
    settings = get_settings()
    if not settings.gemini_api_key:
        sys.exit("Falta GEMINI_API_KEY (definila en .env).")
    try:
        asyncio.run(_ejecutar(build_application(settings), presentador))
    except (KeyboardInterrupt, EOFError):
        pass


if __name__ == "__main__":
    main()
