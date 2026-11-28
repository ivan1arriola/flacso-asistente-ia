"""Persistencia de cuentas locales para el panel de administración."""

import asyncio
import hashlib
import hmac
import secrets
from datetime import UTC, datetime

from sqlalchemy import Boolean, Column, DateTime, MetaData, String, Table, select, update
from sqlalchemy.ext.asyncio import create_async_engine

_meta = MetaData()
usuarios = Table(
    "admin_usuarios", _meta,
    Column("usuario", String(80), primary_key=True),
    Column("hash_clave", String(256), nullable=False),
    Column("rol", String(16), nullable=False),
    Column("activo", Boolean, nullable=False, default=True),
    Column("ultimo_ingreso", DateTime(timezone=True)),
)
_N, _R, _P = 2**14, 8, 1
# Largo mínimo de la contraseña de un usuario del panel (único lugar donde se define).
MIN_CLAVE = 11


def hash_clave(clave: str, sal: bytes | None = None) -> str:
    sal = sal or secrets.token_bytes(16)
    digest = hashlib.scrypt(clave.encode("utf-8"), salt=sal, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${sal.hex()}${digest.hex()}"


def verificar_clave(clave: str, almacenado: str) -> bool:
    try:
        algoritmo, n, r, p, sal, digest = almacenado.split("$")
        if algoritmo != "scrypt":
            return False
        calculado = hashlib.scrypt(clave.encode("utf-8"), salt=bytes.fromhex(sal),
                                   n=int(n), r=int(r), p=int(p), dklen=len(bytes.fromhex(digest)))
        return hmac.compare_digest(calculado.hex(), digest)
    except (ValueError, TypeError):
        return False


class AdminUsuarioStore:
    def __init__(self, url: str):
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._ready = False

    async def inicializar(self):
        if not self._ready:
            async with self._engine.begin() as conn:
                await conn.run_sync(_meta.create_all)
            self._ready = True

    async def obtener(self, usuario: str) -> dict | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            row = (await conn.execute(select(usuarios).where(usuarios.c.usuario == usuario))).mappings().first()
            return dict(row) if row else None

    async def listar(self) -> list[dict]:
        await self.inicializar()
        async with self._engine.connect() as conn:
            filas = (await conn.execute(select(usuarios).order_by(usuarios.c.usuario))).mappings()
            return [dict(f) for f in filas]

    async def hay_activos(self) -> bool:
        await self.inicializar()
        async with self._engine.connect() as conn:
            consulta = select(usuarios.c.usuario).where(usuarios.c.activo.is_(True)).limit(1)
            return await conn.scalar(consulta) is not None

    async def crear(self, usuario: str, clave: str, rol: str) -> bool:
        await self.inicializar()
        calculado = await asyncio.to_thread(hash_clave, clave)
        async with self._engine.begin() as conn:
            if await conn.scalar(select(usuarios.c.usuario).where(usuarios.c.usuario == usuario)):
                return False
            await conn.execute(usuarios.insert().values(usuario=usuario, hash_clave=calculado, rol=rol, activo=True))
            return True

    async def cambiar_clave(
        self, usuario: str, clave: str, *, hash_previo: str | None = None, reactivar: bool = False,
    ) -> str | None:
        """Devuelve el hash de la clave escrita si se actualizó la cuenta."""
        await self.inicializar()
        calculado = await asyncio.to_thread(hash_clave, clave)
        consulta = update(usuarios).where(usuarios.c.usuario == usuario).values(hash_clave=calculado)
        if reactivar:
            consulta = consulta.values(activo=True)
        else:
            consulta = consulta.where(usuarios.c.activo.is_(True))
        if hash_previo is not None:
            consulta = consulta.where(usuarios.c.hash_clave == hash_previo)
        async with self._engine.begin() as conn:
            r = await conn.execute(consulta)
            return calculado if r.rowcount == 1 else None

    async def desactivar(self, usuario: str) -> bool:
        await self.inicializar()
        async with self._engine.begin() as conn:
            r = await conn.execute(update(usuarios).where(usuarios.c.usuario == usuario).values(activo=False))
            return r.rowcount == 1

    async def registrar_ingreso(self, usuario: str) -> None:
        await self.inicializar()
        async with self._engine.begin() as conn:
            await conn.execute(update(usuarios).where(usuarios.c.usuario == usuario).values(ultimo_ingreso=datetime.now(UTC)))

    async def cantidad(self) -> int:
        return len(await self.listar())

    async def close(self):
        await self._engine.dispose()
