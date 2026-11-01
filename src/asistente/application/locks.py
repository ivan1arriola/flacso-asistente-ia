"""Bloqueos por conversación para evitar colisiones en mensajes concurrentes.

Restricción operativa actual: este bloqueo vive en la memoria de un único proceso
(`--workers 1`). Escalar a varios procesos requiere exclusión transaccional compartida
en la base de datos que cubra todo el turno (lectura, ejecución y guardado).
"""

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator


class KeyedLock:
    """Bloqueo asíncrono por clave en memoria con recuento y limpieza automática.

    Garantiza que dos mensajes simultáneos para la misma sesión (mismo canal y usuario)
    se procesen en orden estricto (uno después de que el otro haya terminado y guardado),
    mientras que usuarios distintos se procesan en paralelo.
    """

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._counts: dict[str, int] = {}
        self._guard = asyncio.Lock()

    def en_espera(self, key: str) -> int:
        """Cantidad de turnos activos o esperando el bloqueo de `key` en este proceso."""
        return self._counts.get(key, 0)

    @asynccontextmanager
    async def acquire(self, key: str) -> AsyncIterator[None]:
        async with self._guard:
            if key not in self._locks:
                self._locks[key] = asyncio.Lock()
                self._counts[key] = 0
            self._counts[key] += 1
            key_lock = self._locks[key]

        acquired = False
        try:
            await key_lock.acquire()
            acquired = True
            yield
        finally:
            if acquired:
                key_lock.release()
            async with self._guard:
                self._counts[key] -= 1
                if self._counts[key] == 0:
                    self._locks.pop(key, None)
                    self._counts.pop(key, None)
