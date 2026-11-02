"""Administración inicial de cuentas del panel."""

import argparse
import asyncio
import getpass
import hmac
import re

from asistente.config import get_settings
from asistente.infrastructure.meta.admin_usuarios import MIN_CLAVE, AdminUsuarioStore


def main():
    parser = argparse.ArgumentParser(prog="asistente-usuarios")
    sub = parser.add_subparsers(dest="accion", required=True)
    crear = sub.add_parser("crear")
    crear.add_argument("usuario")
    crear.add_argument("--rol", choices=("admin", "editor"), default="admin")
    sub.add_parser("listar")
    desactivar = sub.add_parser("desactivar")
    desactivar.add_argument("usuario")
    args = parser.parse_args()
    settings = get_settings()
    if not settings.database_url or ":memory:" in settings.database_url:
        parser.error("Se requiere DATABASE_URL persistente.")
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,80}", getattr(args, "usuario", "x")):
        parser.error("El usuario solo admite letras, números, punto, guion, guion bajo y arroba.")

    async def ejecutar():
        store = AdminUsuarioStore(settings.database_url)
        try:
            if args.accion == "crear":
                clave = getpass.getpass(f"Clave (mínimo {MIN_CLAVE} caracteres): ")
                confirmar = getpass.getpass("Repetir clave: ")
                if len(clave) < MIN_CLAVE or clave != confirmar or (settings.admin_token.get_secret_value() and hmac.compare_digest(clave.encode(), settings.admin_token.get_secret_value().encode())):
                    parser.error(f"Las claves deben coincidir y tener al menos {MIN_CLAVE} caracteres.")
                if not await store.crear(args.usuario, clave, args.rol):
                    parser.error("Ese usuario ya existe.")
                print("Usuario creado.")
            elif args.accion == "listar":
                for u in await store.listar():
                    print(f"{u['usuario']}\t{u['rol']}\t{'activo' if u['activo'] else 'inactivo'}\t{u['ultimo_ingreso'] or 'sin ingresos'}")
            else:
                print("Usuario desactivado." if await store.desactivar(args.usuario) else "No existe.")
        finally:
            await store.close()
    asyncio.run(ejecutar())
