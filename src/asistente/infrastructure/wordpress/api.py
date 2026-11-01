import time
from collections.abc import Callable
from typing import Any

import httpx

from asistente.domain.ports import FuenteNoDisponible


class WordPressApi:
    """GET JSON sobre la REST de WordPress, con caché corta.

    Si WordPress falla se devuelve la última copia válida si no superó la
    antigüedad máxima; sin copia vigente, se lanza FuenteNoDisponible.
    Un 404 devuelve None.
    """

    def __init__(
        self,
        base_url: str,
        http: httpx.AsyncClient | None = None,
        ttl_segundos: float = 300,
        reloj: Callable[[], float] = time.monotonic,
        max_stale_segundos: float = 3600,
    ) -> None:
        self._http = http or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=10.0)
        self._ttl = ttl_segundos
        self._max_stale = max_stale_segundos
        self._reloj = reloj
        self._cache: dict[str, tuple[float, Any]] = {}

    async def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        clave = f"{path}?{sorted((params or {}).items())}"
        guardado = self._cache.get(clave)
        if guardado and self._reloj() - guardado[0] < self._ttl:
            return guardado[1]
        try:
            response = await self._http.get(path, params=params)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            datos = response.json()
        except (httpx.HTTPError, ValueError) as error:
            if guardado and self._reloj() - guardado[0] <= self._max_stale:
                return guardado[1]
            raise FuenteNoDisponible(path) from error
        self._cache[clave] = (self._reloj(), datos)
        return datos

    async def close(self) -> None:
        await self._http.aclose()
