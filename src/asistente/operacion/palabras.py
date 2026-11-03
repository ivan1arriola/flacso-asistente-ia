"""Palabras clave de comentarios por SSH. Provisorio: la administración definitiva será una interfaz web."""

import argparse
import asyncio
import json

from asistente.application.comentarios import RESPUESTAS_PERMITIDAS, validar_disparador
from asistente.config import get_settings
from asistente.domain.comentarios import Disparador, resolver
from asistente.infrastructure.meta.comentarios import DisparadorStore


def _parametros(pares: list[str]) -> dict:
    datos = {}
    for par in pares:
        clave, separador, valor = par.partition("=")
        if not separador or not clave:
            raise SystemExit(f"Parámetro inválido «{par}»: usar clave=valor.")
        datos[clave] = [x.strip() for x in valor.split(";") if x.strip()] if clave == "programas" else valor
    return datos


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Palabras clave que abren una conversación desde un comentario.")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("listar")
    a = sub.add_parser("agregar", help="Crea o reemplaza una palabra clave.")
    a.add_argument("id")
    a.add_argument("--palabras", default="", help="Separadas por coma. Vacío + --publicacion = programa por defecto.")
    a.add_argument("--respuesta", required=True, choices=RESPUESTAS_PERMITIDAS)
    a.add_argument("--param", action="append", default=[], help="clave=valor, p. ej. programa=\"Maestría en ...\"")
    a.add_argument("--publicacion", default="", help="ID de la publicación; vacío = todas.")
    a.add_argument("--inactiva", action="store_true")
    q = sub.add_parser("quitar")
    q.add_argument("id")
    t = sub.add_parser("probar", help="Muestra qué haría el bot con un comentario, sin enviar nada.")
    t.add_argument("comentario")
    t.add_argument("--publicacion", default="")
    return p


async def _ejecutar(args) -> int:
    store = DisparadorStore(get_settings().database_url)
    try:
        if args.comando == "listar":
            for d in await store.listar():
                print(json.dumps({"id": d.id, "palabras": list(d.palabras), "respuesta": d.respuesta,
                                  "parametros": d.parametros, "publicacion": d.publicacion,
                                  "activo": d.activo}, ensure_ascii=False))
        elif args.comando == "agregar":
            d = Disparador(args.id, tuple(p.strip() for p in args.palabras.split(",") if p.strip()),
                           args.respuesta, _parametros(args.param), args.publicacion, not args.inactiva)
            if motivo := validar_disparador(d):
                print(motivo)
                return 1
            await store.guardar(d)
            print("Guardada.")
        elif args.comando == "quitar":
            print("Quitada." if await store.quitar(args.id) else "No existe.")
        else:
            decision = resolver(args.comentario, args.publicacion, await store.listar())
            print(decision.accion + (f" → {decision.disparador.id}" if decision.disparador else ""))
    finally:
        await store.close()
    return 0


def main() -> None:
    args = _parser().parse_args()
    if not get_settings().database_url:
        raise SystemExit("Se requiere DATABASE_URL.")
    raise SystemExit(asyncio.run(_ejecutar(args)))
