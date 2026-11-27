import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import JSON, Column, DateTime, MetaData, String, Table, delete, insert, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from asistente.application.retencion import a_utc
from asistente.domain.ports import FuenteNoDisponible

log = logging.getLogger(__name__)

TTL_SEGUNDOS = 300
MAX_STALE_SEGUNDOS = 86400
ENFRIAMIENTO_SEGUNDOS = 60
MAX_CLAVES = 500

_metadata = MetaData()
wordpress_cache = Table(
    "wordpress_cache",
    _metadata,
    Column("clave", String(512), primary_key=True),
    Column("cuerpo", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("obtenido_en", DateTime(timezone=True), nullable=False, index=True),
)


class WordPressApi:
    """GET JSON sobre la REST de WordPress, con caché corta y copia de respaldo.

    - Copia fresca (hasta el TTL): se usa sin consultar el sitio.
    - Vencida: se consulta el sitio. Si falla se sirve la última copia de memoria o de la
      base (si hay `database_url`) de hasta `max_stale_segundos`; sin copia vigente,
      FuenteNoDisponible. Un 404 devuelve None.
    - Tras un fallo, durante el enfriamiento se sirve la copia sin volver a pedir al sitio.
    - A la base solo va lo que no lleva texto libre de la persona (nada con `search`).
    """

    def __init__(
        self,
        base_url: str,
        http: httpx.AsyncClient | None = None,
        ttl_segundos: float = TTL_SEGUNDOS,
        reloj: Callable[[], float] = time.monotonic,
        max_stale_segundos: float = MAX_STALE_SEGUNDOS,
        database_url: str = "",
        ahora: Callable[[], datetime] = lambda: datetime.now(UTC),
        enfriamiento_segundos: float = ENFRIAMIENTO_SEGUNDOS,
    ) -> None:
        self._http = http or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=10.0)
        self._ttl = ttl_segundos
        self._max_stale = max_stale_segundos
        self._reloj = reloj
        self._ahora = ahora
        self._enfriamiento = enfriamiento_segundos
        self._cache: dict[str, tuple[float, Any]] = {}
        self._enfriando_hasta: dict[str, float] = {}
        self._engine: AsyncEngine | None = (
            create_async_engine(database_url, pool_pre_ping=True) if database_url else None
        )
        self._listo = False
        self._listo_lock = asyncio.Lock()
        self._guardar_lock = asyncio.Lock()  # borrar+insertar no es atómico entre pedidos concurrentes

    async def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        async def obtener() -> Any:
            datos, _ = await self._pedir(path, params)
            return datos

        return await self._con_cache(_clave(path, params), obtener, _persistible(params))

    async def get_json_paginado(
        self, path: str, params: dict[str, Any] | None = None, max_paginas: int = 10
    ) -> Any:
        """Lista completa de un endpoint paginado, consolidada y cacheada como una sola."""
        base = dict(params or {})
        por_pagina = int(base.get("per_page") or 100)

        async def obtener() -> Any:
            todos: list[Any] = []
            vistos: set[Any] = set()
            total = 0
            for pagina in range(1, max_paginas + 1):
                # Pasada la primera, solo el 400 de página inexistente (y sin total anunciado) es el fin;
                # con total anunciado, cualquier fallo es una lista parcial y no se debe tomar como completa.
                fin = _es_404 if pagina == 1 else (_es_pagina_inexistente if not total else _nunca)
                datos, headers = await self._pedir(path, {**base, "page": pagina}, vacio=fin)
                if datos is None:
                    return todos or None
                if not isinstance(datos, list):
                    return datos
                nuevos = [d for d in datos if _id(d) is None or _id(d) not in vistos]
                vistos.update(_id(d) for d in nuevos if _id(d) is not None)
                todos.extend(nuevos)
                # Un plugin que ignora `page` repite la primera página: sin ítems nuevos, se terminó.
                if datos and not nuevos:
                    break
                total = _total_paginas(headers)
                # Sin el header, una página corta marca el final.
                ultima = pagina >= total if total else len(datos) < por_pagina
                if ultima:
                    break
            return todos

        return await self._con_cache(
            _clave(path, base) + "#paginado", obtener, _persistible(base)
        )

    async def _pedir(
        self,
        path: str,
        params: dict[str, Any] | None,
        vacio: Callable[[httpx.Response], bool] = lambda r: _es_404(r),
    ) -> tuple[Any, Mapping[str, str]]:
        try:
            response = await self._http.get(path, params=params)
            if vacio(response):
                return None, response.headers
            response.raise_for_status()
            return response.json(), response.headers
        except (httpx.HTTPError, ValueError, RuntimeError) as error:
            # RuntimeError: cliente ya cerrado durante un cambio de configuración.
            raise FuenteNoDisponible(path) from error

    async def _con_cache(
        self, clave: str, obtener: Callable[[], Awaitable[Any]], persistir: bool
    ) -> Any:
        ahora = self._reloj()
        guardado = self._cache.get(clave)
        if guardado and ahora - guardado[0] < self._ttl:
            return guardado[1]
        if ahora >= self._enfriando_hasta.get(clave, 0):
            try:
                datos = await obtener()
            except FuenteNoDisponible:
                self._enfriando_hasta[clave] = self._reloj() + self._enfriamiento  # tras la espera, no antes
            else:
                if datos is not None:
                    self._recordar(clave, self._reloj(), datos)
                    if persistir:
                        await self._guardar(clave, datos)
                return datos
        if guardado and ahora - guardado[0] <= self._max_stale:
            return guardado[1]
        if persistir and (copia := await self._leer_copia(clave)) is not None:
            return copia
        raise FuenteNoDisponible(clave)

    def _recordar(self, clave: str, ahora: float, datos: Any) -> None:
        # Acotada: sin esto crecería sin fin con cada búsqueda de texto libre.
        self._cache.pop(clave, None)
        self._cache[clave] = (ahora, datos)
        for vieja in [c for c, (t, _) in self._cache.items() if ahora - t > self._max_stale]:
            del self._cache[vieja]
            self._enfriando_hasta.pop(vieja, None)
        while len(self._cache) > MAX_CLAVES:
            vieja = next(iter(self._cache))
            del self._cache[vieja]
            self._enfriando_hasta.pop(vieja, None)

    async def _preparar(self) -> AsyncEngine | None:
        if self._engine is None:
            return None
        async with self._listo_lock:
            if not self._listo:
                async with self._engine.begin() as conn:
                    await conn.run_sync(_metadata.create_all)
                self._listo = True
        return self._engine

    async def _guardar(self, clave: str, datos: Any) -> None:
        # La base es solo respaldo: si falla, la caché de memoria sigue sirviendo.
        try:
            engine = await self._preparar()
            if engine is None:
                return
            ahora = a_utc(self._ahora())
            async with self._guardar_lock, engine.begin() as conn:
                await conn.execute(
                    delete(wordpress_cache).where(
                        (wordpress_cache.c.clave == clave)
                        | (wordpress_cache.c.obtenido_en < ahora - timedelta(seconds=self._max_stale))
                    )
                )
                await conn.execute(
                    insert(wordpress_cache).values(clave=clave, cuerpo=datos, obtenido_en=ahora)
                )
        except Exception as error:
            log.warning("No se pudo guardar la copia de WordPress (%s)", type(error).__name__)

    async def _leer_copia(self, clave: str) -> Any:
        try:
            engine = await self._preparar()
            if engine is None:
                return None
            async with engine.connect() as conn:
                fila = (
                    await conn.execute(
                        select(wordpress_cache.c.cuerpo, wordpress_cache.c.obtenido_en).where(
                            wordpress_cache.c.clave == clave
                        )
                    )
                ).first()
        except Exception as error:
            log.warning("No se pudo leer la copia de WordPress (%s)", type(error).__name__)
            return None
        if fila is None:
            return None
        edad = (a_utc(self._ahora()) - a_utc(fila.obtenido_en)).total_seconds()
        return fila.cuerpo if edad <= self._max_stale else None

    async def close(self) -> None:
        await self._http.aclose()
        if self._engine is not None:
            await self._engine.dispose()


def _clave(path: str, params: dict[str, Any] | None) -> str:
    return f"{path}?{sorted((params or {}).items())}"


def _persistible(params: dict[str, Any] | None) -> bool:
    return "search" not in (params or {})


def _total_paginas(headers: Mapping[str, str]) -> int:
    try:
        return int(headers.get("X-WP-TotalPages", 0))
    except ValueError:
        return 0


def _id(item: Any) -> Any:
    return item.get("id") if isinstance(item, dict) else None


def _es_404(response: httpx.Response) -> bool:
    return response.status_code == 404 and not _sin_ruta(response)


def _es_pagina_inexistente(response: httpx.Response) -> bool:
    """Respuesta de WordPress al pedir una página que no existe: 400 `rest_post_invalid_page_number`."""
    try:
        return response.status_code == 400 and response.json().get("code") == "rest_post_invalid_page_number"
    except (ValueError, AttributeError):
        return False


def _nunca(response: httpx.Response) -> bool:
    return False


def _sin_ruta(response: httpx.Response) -> bool:
    """404 de WordPress porque la ruta no existe (plugin desactivado): es una caída, no «sin datos»."""
    try:
        return response.json().get("code") == "rest_no_route"
    except (ValueError, AttributeError):
        return False
