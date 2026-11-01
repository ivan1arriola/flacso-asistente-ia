"""Consola interactiva: primer canal del asistente.

Comandos: /estado muestra la etapa y el programa en foco; /nuevo reinicia la
conversación; /salir (o línea vacía) termina.
"""

import asyncio
import sys

from asistente.application.messages import IncomingMessage
from asistente.config import get_settings
from asistente.container import Aplicacion, build_application

SESION = "consola:local"


async def _comando(app: Aplicacion, texto: str) -> bool:
    """Devuelve True si el texto era un comando y ya fue atendido."""
    if texto == "/estado":
        estado = (await app.store.load(SESION)).estado
        foco = f"{estado.foco.nombre} ({estado.foco.categoria.value})" if estado.foco else "ninguno"
        print(f"[etapa: {estado.etapa.value} | foco: {foco}]\n")
        return True
    if texto == "/nuevo":
        from asistente.application.ports import Sesion

        await app.store.save(SESION, Sesion())
        print("[conversación reiniciada]\n")
        return True
    return False


async def _loop(app: Aplicacion) -> None:
    print("Asistente FLACSO Uruguay. /estado, /nuevo, /salir.\n")
    while True:
        texto = (await asyncio.to_thread(input, "> ")).strip()
        if not texto or texto == "/salir":
            return
        if await _comando(app, texto):
            continue
        respuesta = await app.agent.reply(
            IncomingMessage(channel="consola", user_id="local", text=texto)
        )
        print(f"\n{respuesta}\n")


def main() -> None:
    settings = get_settings()
    if not settings.gemini_api_key:
        sys.exit("Falta GEMINI_API_KEY (definila en .env).")
    try:
        asyncio.run(_loop(build_application(settings)))
    except (KeyboardInterrupt, EOFError):
        pass


if __name__ == "__main__":
    main()
