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
import logging
import sys

from asistente.application.messages import IncomingMessage
from asistente.application.presentacion import (
    Mensaje,
    MensajeBotones,
    MensajeLista,
    MensajeRespuestasRapidas,
    MensajeTexto,
    Presentador,
    presentador_de,
)
from asistente.application.respuesta import Opcion
from asistente.config import get_settings
from asistente.container import Aplicacion, build_application

SESION = "consola:local"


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
            texto = elegibles[int(texto) - 1].texto_al_elegir
            print(f"  (elegiste: {texto})")
        respuesta = await app.agent.responder(
            IncomingMessage(channel="consola", user_id="local", text=texto)
        )
        # Las opciones valen solo para el mensaje siguiente, como las respuestas rápidas de Meta.
        elegibles = _dibujar(presentador.presentar(respuesta))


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
        asyncio.run(_loop(build_application(settings), presentador))
    except (KeyboardInterrupt, EOFError):
        pass


if __name__ == "__main__":
    main()
