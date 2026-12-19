"""Comentarios públicos de Instagram: lectura del webhook y bandeja durable.

Mismo criterio que los mensajes privados: se guarda antes de responder 200, se procesa aparte y
ningún resultado incierto se reintenta a ciegas.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, MetaData, String, Table, Text, and_, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from asistente.application.formato import enmascarar_datos_personales
from asistente.domain.comentarios import Disparador
from asistente.infrastructure.meta.models import MetaCuenta
from asistente.infrastructure.meta.store import ColaLlena


@dataclass(frozen=True)
class ComentarioMeta:
    comentario_id: str
    channel: str
    account_id: str
    user_id: str
    publicacion_id: str
    texto: str
    occurred_at: datetime

    @property
    def conversation_id(self) -> str:
        # Igual que la de un mensaje privado de esa persona: ahí continúa la conversación.
        return f"{self.channel}:{self.account_id}:{self.user_id}"


def normalizar_comentarios(payload: Any, cuenta: MetaCuenta) -> list[ComentarioMeta]:
    """Comentarios nuevos de otras personas en publicaciones de la cuenta (Instagram y Página de Facebook).

    Descarta los de la propia cuenta (incluida nuestra respuesta pública, para no entrar en bucle),
    las respuestas dentro de un hilo y todo lo que no sea texto. Nunca lanza.
    """
    objeto = "instagram" if cuenta.channel == "instagram" else "page"
    if not isinstance(payload, dict) or payload.get("object") != objeto:
        return []
    leer = _comentario if cuenta.channel == "instagram" else _comentario_pagina
    encontrados: dict[str, ComentarioMeta] = {}
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict) or str(entry.get("id", "")) != cuenta.account_id:
            continue
        # Instagram Login entrega field/value directo en la entrada; Unified Login, dentro de changes[].
        for cambio in [*(entry.get("changes") or []), entry]:
            try:
                c = leer(cambio, entry, cuenta)
            except Exception:
                continue
            if c is not None:
                encontrados[c.comentario_id] = c
    return list(encontrados.values())


def _comentario(cambio: Any, entry: dict, cuenta: MetaCuenta) -> ComentarioMeta | None:
    if not isinstance(cambio, dict) or cambio.get("field") != "comments":
        return None
    valor = cambio.get("value")
    if not isinstance(valor, dict) or valor.get("parent_id"):
        return None
    autor = str((valor.get("from") or {}).get("id") or "")
    media = str((valor.get("media") or {}).get("id") or "")
    comentario_id, texto = str(valor.get("id") or valor.get("comment_id") or ""), valor.get("text")
    if not (autor and media and comentario_id) or autor == cuenta.account_id:
        return None
    if not isinstance(texto, str) or not texto.strip():
        return None
    return _armar(cuenta, comentario_id, autor, media, texto, entry.get("time"))


def _comentario_pagina(cambio: Any, entry: dict, cuenta: MetaCuenta) -> ComentarioMeta | None:
    """Comentario nuevo en el feed de la Página (también en anuncios): field «feed», item «comment», verbo «add»."""
    if not isinstance(cambio, dict) or cambio.get("field") != "feed":
        return None
    valor = cambio.get("value")
    if not isinstance(valor, dict) or valor.get("item") != "comment" or valor.get("verb") != "add":
        return None
    publicacion = str(valor.get("post_id") or "")
    if str(valor.get("parent_id") or publicacion) != publicacion:
        return None  # respuesta dentro de un hilo
    autor, comentario_id, texto = str((valor.get("from") or {}).get("id") or ""), str(valor.get("comment_id") or ""), valor.get("message")
    if not (autor and publicacion and comentario_id) or autor == cuenta.account_id:
        return None
    if not isinstance(texto, str) or not texto.strip():
        return None
    return _armar(cuenta, comentario_id, autor, publicacion, texto, valor.get("created_time"))


def _armar(cuenta: MetaCuenta, comentario_id: str, autor: str, publicacion: str, texto: str, momento: Any) -> ComentarioMeta:
    try:
        ocurrio = datetime.fromtimestamp(int(momento), tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        ocurrio = datetime.now(UTC)
    # La gente pone su correo o teléfono en el comentario: no se guarda.
    texto = enmascarar_datos_personales(texto)
    return ComentarioMeta(comentario_id, cuenta.channel, cuenta.account_id, autor, publicacion, texto, ocurrio)


_metadata = MetaData()
comentarios = Table(
    "meta_comentarios", _metadata,
    Column("orden", Integer, primary_key=True, autoincrement=True),
    Column("comentario_id", String(128), unique=True, nullable=False),
    Column("channel", String(20), nullable=False),
    Column("account_id", String(128), nullable=False),
    Column("user_id", String(128), nullable=False),
    Column("publicacion_id", String(128), nullable=False),
    Column("texto", Text, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("status", String(20), nullable=False, index=True),
    Column("codigo", String(64), nullable=False, default=""),
    # Lo ya decidido, para no volver a armarlo (ni a consultar al sitio) si se corta el envío.
    Column("privado", Text, nullable=False, default=""),
    Column("publico", Text, nullable=False, default=""),
    Column("privado_status", String(20), nullable=False, default=""),
    Column("publico_status", String(20), nullable=False, default=""),
)
disparadores = Table(
    "meta_disparadores", _metadata,
    Column("id", String(64), primary_key=True),
    Column("palabras", JSON, nullable=False),
    Column("respuesta", String(64), nullable=False),
    Column("parametros", JSON, nullable=False),
    Column("publicacion", String(128), nullable=False, default=""),
    Column("activo", Boolean, nullable=False, default=True),
)

_ESTADOS = {"enviada": "sent", "rechazada": "rejected", "incierta": "uncertain", "simulada": "simulated"}
_ESTADOS_TERMINALES = ("done", "simulated", "ignored", "expired", "resolved")
_SIN_CUERPOS = dict(texto="", privado="", publico="")


def _comentario_de(row) -> ComentarioMeta:
    fecha = row["occurred_at"]
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=UTC)
    return ComentarioMeta(
        row["comentario_id"], row["channel"], row["account_id"], row["user_id"],
        row["publicacion_id"], row["texto"], fecha,
    )


class ComentarioStore:
    def __init__(self, url: str, max_pendientes: int = 1000) -> None:
        if not url or ":memory:" in url and not url.startswith("sqlite"):
            raise ValueError("Se requiere una base SQL para la bandeja de comentarios.")
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._max = max_pendientes
        self._ready = False
        self._lock = asyncio.Lock()

    async def inicializar(self) -> None:
        async with self._lock:
            if not self._ready:
                async with self._engine.begin() as conn:
                    await conn.run_sync(_metadata.create_all)
                self._ready = True

    async def guardar(self, nuevos: list[ComentarioMeta]) -> int:
        await self.inicializar()
        unicos = {c.comentario_id: c for c in nuevos}
        if not unicos:
            return 0
        async with self._lock, self._engine.begin() as conn:
            existentes = set((await conn.execute(
                select(comentarios.c.comentario_id).where(comentarios.c.comentario_id.in_(unicos))
            )).scalars())
            faltan = [c for k, c in unicos.items() if k not in existentes]
            if not faltan:
                return 0
            pendientes = await conn.scalar(select(func.count()).select_from(comentarios).where(
                comentarios.c.status.in_(["pending", "processing", "prepared", "review"])
            ))
            if pendientes + len(faltan) > self._max:
                raise ColaLlena()
            for c in faltan:
                await conn.execute(comentarios.insert().values(
                    comentario_id=c.comentario_id, channel=c.channel, account_id=c.account_id,
                    user_id=c.user_id, publicacion_id=c.publicacion_id, texto=c.texto,
                    occurred_at=c.occurred_at, status="pending", codigo="",
                    privado="", publico="", privado_status="", publico_status="",
                ))
            return len(faltan)

    async def reclamar(self) -> ComentarioMeta | None:
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            row = (await conn.execute(select(comentarios).where(
                comentarios.c.status == "pending"
            ).order_by(comentarios.c.orden).limit(1))).mappings().first()
            if row is None:
                return None
            await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == row["comentario_id"]
            ).values(status="processing"))
            return _comentario_de(row)

    async def descartar_ajenos(self, cuentas: frozenset[tuple[str, str]]) -> None:
        """Pendientes y preparados de una cuenta que ya no está configurada: a revisión, sin enviarse."""
        propias = or_(*(and_(comentarios.c.channel == c, comentarios.c.account_id == a) for c, a in cuentas))
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(comentarios.update().where(
                comentarios.c.status.in_(("pending", "prepared")), not_(propias),
            ).values(status="review", codigo="account_not_configured", **_SIN_CUERPOS))

    async def ya_atendido(self, user_id: str, publicacion_id: str, excepto: str) -> bool:
        """¿Esta persona ya tiene un mensaje privado armado o enviado por esta publicación?"""
        await self.inicializar()
        async with self._engine.connect() as conn:
            return bool(await conn.scalar(select(func.count()).select_from(comentarios).where(
                comentarios.c.user_id == user_id, comentarios.c.publicacion_id == publicacion_id,
                comentarios.c.comentario_id != excepto,
                or_(comentarios.c.status.in_(["prepared", "done", "simulated", "review"]),
                    # Se moderó después de escribirle: la persona ya recibió (o pudo recibir) su mensaje.
                    comentarios.c.privado_status.in_(["sending", "sent", "simulated", "uncertain"])),
            )))

    async def preparar(
        self, comentario_id: str, privado: str, publico: str, *,
        guardar_sesion: Callable[[AsyncConnection], Awaitable[None]] | None = None,
    ) -> None:
        async with self._lock, self._engine.begin() as conn:
            # Si alguien lo ocultó mientras se armaba la respuesta, ya no está en «processing» y no se contesta.
            r = await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == comentario_id, comentarios.c.status == "processing"
            ).values(status="prepared", privado=privado, publico=publico,
                     privado_status="pending", publico_status="pending"))
            if r.rowcount == 1 and guardar_sesion is not None:
                await guardar_sesion(conn)

    async def retirar_de_la_cola(self, comentario_id: str) -> str:
        """Para ocultarlo sin que salga una respuesta. Devuelve a qué estado volver si no se oculta («» = no estaba en cola)."""
        async with self._lock, self._engine.begin() as conn:
            antes = await conn.scalar(select(comentarios.c.status).where(comentarios.c.comentario_id == comentario_id))
            if antes not in ("pending", "processing", "prepared"):
                return ""
            r = await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == comentario_id, comentarios.c.status == antes
            ).values(status="moderation", codigo="hiding"))
            if r.rowcount != 1:
                return ""
            return "prepared" if antes == "prepared" else "pending"

    async def marcar_moderado(self, comentario_id: str, codigo: str) -> None:
        """Anota la decisión sin pisar que el comentario ya se había atendido."""
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == comentario_id, comentarios.c.status == "moderation"
            ).values(codigo=codigo))

    async def devolver_a_la_cola(self, comentario_id: str) -> None:
        """Una falsa alarma sigue su curso, salvo que ya se le haya escrito a la persona."""
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == comentario_id, comentarios.c.status.in_(("moderation", "processing")),
                comentarios.c.privado_status.in_(("", "pending")),
            ).values(status="pending", codigo="moderation_cleared"))

    async def siguiente_preparado(self) -> tuple[ComentarioMeta, dict] | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            row = (await conn.execute(select(comentarios).where(
                comentarios.c.status == "prepared"
            ).order_by(comentarios.c.orden).limit(1))).mappings().first()
            if row is None:
                return None
            return _comentario_de(row), {k: row[k] for k in ("privado", "publico", "privado_status", "publico_status")}

    async def reservar(self, comentario_id: str, parte: str) -> bool:
        columna = comentarios.c[f"{parte}_status"]
        async with self._lock, self._engine.begin() as conn:
            r = await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == comentario_id, columna == "pending", comentarios.c.status == "prepared"
            ).values({f"{parte}_status": "sending"}))
            return r.rowcount == 1

    async def resultado(self, comentario_id: str, parte: str, estado: str, codigo: str = "") -> None:
        """`parte` es «privado» o «publico». Un rechazo o una duda del privado pasan a revisión."""
        status = _ESTADOS[estado]
        async with self._lock, self._engine.begin() as conn:
            valores: dict[str, Any] = {f"{parte}_status": status}
            if status in ("rejected", "uncertain"):
                valores.update(status="review", codigo=f"{parte}_{status}{f':{codigo}' if codigo else ''}"[:64])
            elif parte == "publico":
                valores.update(status="simulated" if status == "simulated" else "done", **_SIN_CUERPOS)
            await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == comentario_id
            ).values(valores))

    async def marcar(self, comentario_id: str, status: str, codigo: str) -> None:
        cuerpos = _SIN_CUERPOS if status in _ESTADOS_TERMINALES else {}
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == comentario_id
            ).values(status=status, codigo=codigo, **cuerpos))

    async def canal(self, comentario_id: str) -> str | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            return await conn.scalar(select(comentarios.c.channel).where(
                comentarios.c.comentario_id == comentario_id
            ))

    async def estado(self, comentario_id: str) -> str | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            return await conn.scalar(select(comentarios.c.status).where(
                comentarios.c.comentario_id == comentario_id
            ))

    async def recuperar_interrumpidos(self) -> None:
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            await conn.execute(comentarios.update().where(comentarios.c.status == "processing").values(
                status="review", codigo="processing_interrupted"
            ))
            for parte in ("privado", "publico"):
                columna = comentarios.c[f"{parte}_status"]
                await conn.execute(comentarios.update().where(columna == "sending").values(
                    {f"{parte}_status": "uncertain", "status": "review", "codigo": f"{parte}_interrupted"}
                ))

    async def ultimo_recibido(self) -> datetime | None:
        await self.inicializar()
        async with self._engine.connect() as conn:
            fecha = await conn.scalar(select(func.max(comentarios.c.occurred_at)))
        return fecha if fecha is None or fecha.tzinfo else fecha.replace(tzinfo=UTC)

    async def rechazadas(self, desde: datetime) -> dict[str, int]:
        """Cuántas respuestas rechazó Meta en cada red desde esa fecha."""
        await self.inicializar()
        c = comentarios.c
        async with self._engine.connect() as conn:
            return dict((await conn.execute(select(c.channel, func.count()).where(
                or_(c.privado_status == "rejected", c.publico_status == "rejected"), c.occurred_at >= desde,
            ).group_by(c.channel))).all())

    async def recuentos(self) -> dict[str, int]:
        await self.inicializar()
        async with self._engine.connect() as conn:
            return dict((await conn.execute(
                select(comentarios.c.status, func.count()).group_by(comentarios.c.status)
            )).all())

    async def revisiones(self) -> list[dict]:
        """Códigos e identificadores técnicos sin exponer el texto del comentario."""
        await self.inicializar()
        async with self._engine.connect() as conn:
            rows = await conn.execute(select(comentarios.c.comentario_id, comentarios.c.codigo).where(
                comentarios.c.status == "review"
            ).order_by(comentarios.c.orden).limit(100))
            return [dict(r) for r in rows.mappings()]

    async def cerrar_revision(self, key: str) -> bool:
        """Marca la revisión como resuelta; no reintenta mensajes ni comentarios."""
        await self.inicializar()
        async with self._lock, self._engine.begin() as conn:
            result = await conn.execute(comentarios.update().where(
                comentarios.c.comentario_id == key, comentarios.c.status == "review"
            ).values(status="resolved", codigo="operator_resolved", **_SIN_CUERPOS))
            return result.rowcount == 1

    async def close(self) -> None:
        await self._engine.dispose()


class DisparadorStore:
    """Palabras clave: lo que el equipo configura. Las lee el consumidor en cada comentario."""

    def __init__(self, url: str) -> None:
        self._engine = create_async_engine(url, pool_pre_ping=True)
        self._ready = False

    async def _inicializar(self) -> None:
        if not self._ready:
            async with self._engine.begin() as conn:
                await conn.run_sync(_metadata.create_all)
            self._ready = True

    async def listar(self) -> list[Disparador]:
        await self._inicializar()
        async with self._engine.connect() as conn:
            rows = (await conn.execute(select(disparadores).order_by(disparadores.c.id))).mappings()
            return [
                Disparador(r["id"], tuple(r["palabras"]), r["respuesta"], dict(r["parametros"]),
                           r["publicacion"], bool(r["activo"]))
                for r in rows
            ]

    async def activos(self) -> list[Disparador]:
        return [d for d in await self.listar() if d.activo]

    async def guardar(self, d: Disparador) -> None:
        await self._inicializar()
        valores = dict(palabras=list(d.palabras), respuesta=d.respuesta, parametros=dict(d.parametros),
                       publicacion=d.publicacion, activo=d.activo)
        async with self._engine.begin() as conn:
            actualizado = await conn.execute(disparadores.update().where(disparadores.c.id == d.id).values(valores))
            if actualizado.rowcount == 0:
                await conn.execute(disparadores.insert().values(id=d.id, **valores))

    async def quitar(self, id: str) -> bool:
        await self._inicializar()
        async with self._engine.begin() as conn:
            return (await conn.execute(disparadores.delete().where(disparadores.c.id == id))).rowcount == 1

    async def close(self) -> None:
        await self._engine.dispose()
