"""Publicaciones de Instagram: identificadores de sus enlaces y a qué programas, seminarios y eventos se vinculan.

Estados: pendiente (todavía sin aviso) → avisando (alguien reclamó el envío; solo esa persona manda el aviso) →
preguntada (aviso enviado, espera una decisión) → etiquetada (con vínculos) o sin_vinculo. Una publicación
etiquetada o sin vínculo se puede reabrir (vuelve a preguntada) para corregirla.
"""

import asyncio
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import (
    JSON, BigInteger, Column, DateTime, Integer, MetaData, String, Table, Text, and_, func, inspect, or_, select, text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

_metadata = MetaData()


def _lista(nombre: str) -> Column:
    return Column(nombre, JSON, nullable=False, default=list)


publicaciones = Table(
    "meta_publicaciones", _metadata,
    Column("publicacion_id", String(64), primary_key=True),  # media id numérico
    Column("enlace", Text, nullable=False, default=""),
    Column("epigrafe", String(300), nullable=False, default=""),
    Column("fecha", DateTime(timezone=True)),  # nula si Graph no la da
    _lista("programas"),  # solo lo confirmado: ids de ofertas, de seminarios y de eventos
    _lista("seminarios"),
    _lista("eventos"),
    _lista("sugerido_programas"),  # lo que mostró el aviso: es lo que se confirma
    _lista("sugerido_seminarios"),
    _lista("sugerido_eventos"),
    Column("estado", String(20), nullable=False, index=True),
    Column("mensaje_id", BigInteger),  # del aviso de Telegram, para editarlo
    Column("intento", Integer, nullable=False, default=0, server_default="0"),  # cuenta los avisos; los botones lo llevan
    Column("creado_en", DateTime(timezone=True), nullable=False),
    Column("actualizado_en", DateTime(timezone=True), nullable=False),
    Column("actualizado_por", String(80), nullable=False, default=""),
)
_ABIERTOS = ("preguntada", "avisando")
_POR_DECIDIR = ("preguntada", "pendiente")
MAX_EPIGRAFE = 300
TIPOS = ("programas", "seminarios", "eventos")


def codigo_de_publicacion(texto: str, *, solo_enlace: bool = False) -> str:
    if not solo_enlace and re.fullmatch(r"[A-Za-z0-9_-]{5,}", texto):
        return texto
    try:
        url = urlsplit(texto if "://" in texto else f"https://{texto}")
        if url.scheme not in ("http", "https") or url.hostname not in (
            "instagram.com", "www.instagram.com", "m.instagram.com",
        ):
            return ""
    except ValueError:
        return ""
    enlace = re.fullmatch(r"/(?:p|reel|reels|tv)/([A-Za-z0-9_-]{1,64})/?", url.path)
    return enlace.group(1) if enlace else ""


class PublicacionStore:
    def __init__(self, url: str) -> None:
        if not url or ":memory:" in url and not url.startswith("sqlite"):
            raise ValueError("Se requiere una base SQL para las publicaciones.")
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._ready = False
        self._lock = asyncio.Lock()

    async def inicializar(self) -> None:
        async with self._lock:
            if not self._ready:
                async with self._engine.begin() as conn:
                    await conn.run_sync(_metadata.create_all)
                    # shortcut: sin Alembic, la columna nueva se agrega a mano si falta; pasar a migraciones si el esquema crece.
                    columnas = await conn.run_sync(
                        lambda c: {x["name"] for x in inspect(c).get_columns(publicaciones.name)})
                    if "intento" not in columnas:
                        await conn.execute(text(
                            f"ALTER TABLE {publicaciones.name} ADD COLUMN intento INTEGER NOT NULL DEFAULT 0"))
                self._ready = True

    async def _actualizar(self, donde: list, valores: dict) -> bool:
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            r = await conn.execute(publicaciones.update().where(*donde).values(
                actualizado_en=datetime.now(UTC), **valores))
            return r.rowcount == 1

    async def insertar(self, publicacion_id: str, enlace: str = "", epigrafe: str = "",
                       fecha: datetime | None = None, estado: str = "pendiente") -> bool:
        """False si ya la conocíamos (la clave primaria lo decide: cinco avisos simultáneos no duplican)."""
        await self.inicializar()
        ahora = datetime.now(UTC)
        try:
            async with self._lock, self._engine.begin() as conn:
                await conn.execute(publicaciones.insert().values(
                    publicacion_id=publicacion_id, enlace=enlace, epigrafe=epigrafe[:MAX_EPIGRAFE], fecha=fecha, estado=estado,
                    creado_en=ahora, actualizado_en=ahora, actualizado_por="", programas=[], seminarios=[],
                    eventos=[], sugerido_programas=[], sugerido_seminarios=[], sugerido_eventos=[]))
        except IntegrityError:
            return False
        return True

    async def obtener(self, publicacion_id: str) -> dict | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            fila = (await conn.execute(select(publicaciones).where(
                publicaciones.c.publicacion_id == publicacion_id))).mappings().first()
            return dict(fila) if fila else None

    async def listar(self, estado: str | None = None, limite: int = 200) -> list[dict]:
        """Las más nuevas primero; el filtro por estado se aplica antes del límite."""
        await self.inicializar()
        consulta = select(publicaciones).order_by(publicaciones.c.creado_en.desc()).limit(limite)
        if estado:
            consulta = consulta.where(publicaciones.c.estado == estado)
        async with self._engine.connect() as conn:
            return [dict(f) for f in (await conn.execute(consulta)).mappings()]

    async def reclamar(self, publicacion_id: str) -> bool:
        """pendiente → avisando, atómico: solo quien lo logra manda el aviso. Cada reclamo es un intento nuevo."""
        return await self._actualizar([publicaciones.c.publicacion_id == publicacion_id,
                                       publicaciones.c.estado == "pendiente"],
                                      {"estado": "avisando", "intento": publicaciones.c.intento + 1})

    async def sugerir(self, publicacion_id: str, sugerido: dict[str, list[int]], enlace: str, epigrafe: str) -> None:
        """Guarda lo que se va a mostrar, antes de enviarlo, para que un toque rápido confirme exactamente eso."""
        await self._actualizar([publicaciones.c.publicacion_id == publicacion_id], {
            "sugerido_programas": sugerido["programas"], "sugerido_seminarios": sugerido["seminarios"],
            "sugerido_eventos": sugerido["eventos"], "enlace": enlace, "epigrafe": epigrafe[:MAX_EPIGRAFE]})

    async def avisada(self, publicacion_id: str, mensaje_id: int) -> None:
        """Guarda el mensaje de Telegram; avisando → preguntada si nadie decidió entretanto."""
        donde = publicaciones.c.publicacion_id == publicacion_id
        await self._actualizar([donde], {"mensaje_id": mensaje_id})
        await self._actualizar([donde, publicaciones.c.estado == "avisando"], {"estado": "preguntada"})

    async def devolver(self, publicacion_id: str) -> None:
        """El aviso falló: avisando → pendiente, para reintentarlo en la próxima corrida."""
        await self._actualizar([publicaciones.c.publicacion_id == publicacion_id,
                                publicaciones.c.estado == "avisando"], {"estado": "pendiente"})

    async def confirmar(self, publicacion_id: str, quien: str, intento: int | None) -> bool:
        """Aplica lo sugerido; solo desde preguntada o avisando y solo si el botón es del último aviso."""
        if intento is None:  # botón anterior a los intentos: no se sabe qué mostró
            return False
        c = publicaciones.c
        return await self._actualizar([c.publicacion_id == publicacion_id, c.estado.in_(_ABIERTOS),
                                       c.intento == intento], {
            "programas": c.sugerido_programas, "seminarios": c.sugerido_seminarios, "eventos": c.sugerido_eventos,
            "estado": "etiquetada", "actualizado_por": quien[:80]})

    async def descartar(self, publicacion_id: str, quien: str, intento: int | None) -> bool:
        if intento is None:
            return False
        c = publicaciones.c
        return await self._actualizar([c.publicacion_id == publicacion_id, c.estado.in_(_ABIERTOS),
                                       c.intento == intento], {
            **{t: [] for t in TIPOS}, "estado": "sin_vinculo", "actualizado_por": quien[:80]})

    async def marcar(self, publicacion_id: str, intento: int, sugerido: dict[str, list[int]]) -> bool:
        """Cambia lo que se va a confirmar; solo con el aviso abierto y si el botón es del último aviso."""
        c = publicaciones.c
        return await self._actualizar([c.publicacion_id == publicacion_id, c.estado.in_(_ABIERTOS), c.intento == intento],
                                      {f"sugerido_{t}": sugerido[t] for t in TIPOS})

    async def reabrir(self, publicacion_id: str, intento: int, mensaje_id: int | None) -> bool:
        """Una decisión ya tomada vuelve a preguntada, con sus vínculos como punto de partida."""
        c = publicaciones.c
        return await self._actualizar([c.publicacion_id == publicacion_id, c.estado.in_(("etiquetada", "sin_vinculo")),
                                       c.intento == intento], {
            **{f"sugerido_{t}": c[t] for t in TIPOS}, "estado": "preguntada", "intento": c.intento + 1,
            "mensaje_id": mensaje_id})

    async def reponer(self, publicacion_id: str) -> None:
        """preguntada → pendiente, para volver a mandar el aviso."""
        await self._actualizar([publicaciones.c.publicacion_id == publicacion_id,
                                publicaciones.c.estado == "preguntada"], {"estado": "pendiente"})

    async def por_mensaje(self, mensaje_id: int) -> dict | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            fila = (await conn.execute(select(publicaciones).where(
                publicaciones.c.mensaje_id == mensaje_id))).mappings().first()
            return dict(fila) if fila else None

    async def contar_por_decidir(self) -> int:
        await self.inicializar()
        async with self._engine.connect() as conn:
            return await conn.scalar(select(func.count()).where(publicaciones.c.estado.in_(_POR_DECIDIR)))

    async def contar_por_estado(self) -> dict[str, int]:
        await self.inicializar()
        c = publicaciones.c
        async with self._engine.connect() as conn:
            return {e: n for e, n in await conn.execute(select(c.estado, func.count()).group_by(c.estado))}

    async def pagina(self, estados: tuple[str, ...], desde: int, cantidad: int) -> list[dict]:
        """Las publicadas más recientemente primero; sin fecha de publicación cuenta la de alta."""
        await self.inicializar()
        c = publicaciones.c
        consulta = select(publicaciones).where(c.estado.in_(estados)).order_by(
            func.coalesce(c.fecha, c.creado_en).desc(), c.publicacion_id.desc()).offset(desde).limit(cantidad)
        async with self._engine.connect() as conn:
            return [dict(f) for f in (await conn.execute(consulta)).mappings()]

    async def por_codigo(self, codigo: str) -> dict | None:
        """La publicación cuyo enlace lleva ese código de Instagram (distingue mayúsculas)."""
        await self.inicializar()
        consulta = select(publicaciones).where(publicaciones.c.enlace.contains(codigo, autoescape=True))
        async with self._engine.connect() as conn:
            filas = (await conn.execute(consulta)).mappings().all()
        return next((dict(f) for f in filas if codigo_de_publicacion(f["enlace"], solo_enlace=True) == codigo), None)

    async def siguiente_por_decidir(self, despues_de: str = "") -> dict | None:
        """La más nueva que espera una decisión; con `despues_de`, la que le sigue aunque aquella ya esté resuelta."""
        anterior = await self.obtener(despues_de) if despues_de else None
        c = publicaciones.c
        consulta = select(publicaciones).where(c.estado.in_(_POR_DECIDIR)).order_by(
            c.creado_en.desc(), c.publicacion_id.desc()).limit(1)
        if anterior:
            consulta = consulta.where(or_(c.creado_en < anterior["creado_en"], and_(
                c.creado_en == anterior["creado_en"], c.publicacion_id < despues_de)))
        async with self._engine.connect() as conn:
            fila = (await conn.execute(consulta)).mappings().first()
            return dict(fila) if fila else None

    async def guardar(self, publicacion_id: str, vinculos: dict[str, list[int]], quien: str) -> bool:
        """Edición desde el panel: desde cualquier estado. Sin ningún vínculo queda «sin_vinculo»."""
        return await self._actualizar([publicaciones.c.publicacion_id == publicacion_id], {
            **{t: vinculos[t] for t in TIPOS}, "actualizado_por": quien[:80],
            "estado": "etiquetada" if any(vinculos[t] for t in TIPOS) else "sin_vinculo"})

    async def recuperar_interrumpidos(self) -> int:
        """Tras un reinicio, lo que quedó en «avisando» vuelve a pendiente."""
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            r = await conn.execute(publicaciones.update().where(publicaciones.c.estado == "avisando").values(
                estado="pendiente"))
            return r.rowcount

    async def close(self) -> None:
        await self._engine.dispose()
