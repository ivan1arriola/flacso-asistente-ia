"""Avisos de moderación y lo que se decidió con cada uno. Una fila por comentario sospechoso.

Estados: pendiente (esperando a una persona) → procesando (alguien pulsó; evita decisiones dobles) →
oculto / eliminado / falsa_alarma. Un comentario oculto puede pasar a mostrado.
"""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import BigInteger, Column, DateTime, MetaData, String, Table, Text, and_, func, or_, select
from sqlalchemy.ext.asyncio import create_async_engine

_metadata = MetaData()
avisos = Table(
    "meta_moderacion", _metadata,
    Column("comentario_id", String(128), primary_key=True),
    Column("publicacion_id", String(128), nullable=False),
    Column("texto", Text, nullable=False),  # ya con correos y teléfonos enmascarados
    Column("categoria", String(20), nullable=False),
    Column("motivo", Text, nullable=False, default=""),
    Column("aviso", Text, nullable=False, default=""),  # el mensaje enviado, para editarlo al decidir
    Column("fuentes", String(60), nullable=False, default=""),  # capas que lo detectaron, separadas por coma
    Column("estado", String(20), nullable=False, index=True),
    Column("mensaje_id", BigInteger),
    Column("creado", DateTime(timezone=True), nullable=False),
    Column("decidido_por", String(80), nullable=False, default=""),
    Column("decidido_en", DateTime(timezone=True)),
)


_POR_DECIDIR = ("pendiente", "aviso_fallido")


class ModeracionStore:
    def __init__(self, url: str) -> None:
        if not url or ":memory:" in url and not url.startswith("sqlite"):
            raise ValueError("Se requiere una base SQL para la moderación.")
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._ready = False
        self._lock = asyncio.Lock()

    async def inicializar(self) -> None:
        async with self._lock:
            if not self._ready:
                async with self._engine.begin() as conn:
                    await conn.run_sync(_metadata.create_all)
                self._ready = True

    async def crear(self, comentario_id: str, publicacion_id: str, texto: str, categoria: str, motivo: str,
                    aviso: str, fuentes: str = "") -> bool:
        """False si ya había un aviso para ese comentario."""
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            existe = await conn.scalar(select(avisos.c.comentario_id).where(avisos.c.comentario_id == comentario_id))
            if existe:
                return False
            await conn.execute(avisos.insert().values(
                comentario_id=comentario_id, publicacion_id=publicacion_id, texto=texto, categoria=categoria,
                motivo=motivo, aviso=aviso, fuentes=fuentes, estado="pendiente", creado=datetime.now(UTC), decidido_por="",
            ))
            return True

    async def fijar_mensaje(self, comentario_id: str, mensaje_id: int) -> None:
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(avisos.update().where(avisos.c.comentario_id == comentario_id).values(mensaje_id=mensaje_id))

    async def obtener(self, comentario_id: str) -> dict | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            fila = (await conn.execute(select(avisos).where(avisos.c.comentario_id == comentario_id))).mappings().first()
            return dict(fila) if fila else None

    async def transicion(self, comentario_id: str, desde: str, hacia: str, quien: str = "") -> bool:
        """Cambia de estado solo si está en `desde` (atómico: dos pulsaciones no deciden dos veces)."""
        await self.inicializar()
        valores: dict = {"estado": hacia}
        if hacia in ("oculto", "eliminado", "falsa_alarma", "mostrado"):
            valores |= {"decidido_por": quien[:80], "decidido_en": datetime.now(UTC)}
        async with self._lock, self._engine.begin() as conn:
            r = await conn.execute(avisos.update().where(
                avisos.c.comentario_id == comentario_id, avisos.c.estado == desde
            ).values(valores))
            return r.rowcount == 1

    async def recuperar_interrumpidos(self) -> int:
        """Tras un reinicio, lo que quedó en «procesando» vuelve a poder decidirse (o reenviarse si no hubo aviso)."""
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            # También «pendiente» sin mensaje: el proceso murió entre crear la fila y mandar el aviso.
            sin_aviso = await conn.execute(avisos.update().where(
                avisos.c.estado.in_(("procesando", "pendiente")), avisos.c.mensaje_id.is_(None)).values(estado="aviso_fallido"))
            con_aviso = await conn.execute(avisos.update().where(
                avisos.c.estado == "procesando").values(estado="pendiente"))
            return sin_aviso.rowcount + con_aviso.rowcount

    async def listar(self, limite: int = 50) -> list[dict]:
        await self.inicializar()
        async with self._engine.connect() as conn:
            filas = await conn.execute(select(avisos).order_by(avisos.c.creado.desc()).limit(limite))
            return [dict(f) for f in filas.mappings()]

    async def contar_por_decidir(self) -> int:
        await self.inicializar()
        async with self._engine.connect() as conn:
            return await conn.scalar(select(func.count()).where(avisos.c.estado.in_(_POR_DECIDIR)))

    async def siguiente_por_decidir(self, despues_de: str = "") -> dict | None:
        """El más viejo que espera una decisión; con `despues_de`, el que le sigue aunque aquel ya esté resuelto."""
        anterior = await self.obtener(despues_de) if despues_de else None
        c = avisos.c
        consulta = select(avisos).where(c.estado.in_(_POR_DECIDIR)).order_by(c.creado, c.comentario_id).limit(1)
        if anterior:
            consulta = consulta.where(or_(c.creado > anterior["creado"], and_(
                c.creado == anterior["creado"], c.comentario_id > despues_de)))
        async with self._engine.connect() as conn:
            fila = (await conn.execute(consulta)).mappings().first()
            return dict(fila) if fila else None

    async def estadisticas(self) -> dict[str, dict[str, int]]:
        """Qué tan bien acierta cada capa según lo que decidieron las personas.

        Acierto = se ocultó o eliminó; falsa alarma = se descartó o se volvió a mostrar; el resto, pendiente.
        """
        resultado: dict[str, dict[str, int]] = {}
        for fila in await self.listar(2000):
            for fuente in (f for f in fila["fuentes"].split(",") if f):
                cuentas = resultado.setdefault(fuente, {"aciertos": 0, "falsas": 0, "pendientes": 0})
                if fila["estado"] in ("oculto", "eliminado"):
                    cuentas["aciertos"] += 1
                elif fila["estado"] in ("falsa_alarma", "mostrado"):
                    cuentas["falsas"] += 1
                else:
                    cuentas["pendientes"] += 1
        return resultado

    async def close(self) -> None:
        await self._engine.dispose()
