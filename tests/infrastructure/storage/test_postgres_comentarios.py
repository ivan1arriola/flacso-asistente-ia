"""Bandejas de comentarios contra PostgreSQL real. Se omiten sin TEST_POSTGRES_URL.

    docker compose --profile db up -d db
    $env:TEST_POSTGRES_URL = "postgresql+asyncpg://asistente:asistente@localhost:5432/asistente"   # publicar el puerto antes
    pytest tests/test_postgres_comentarios.py

Usan identificadores únicos por corrida y los borran al terminar: no tocan otras filas.
"""

import asyncio
import os
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete

from asistente.domain.comentarios import Disparador
from asistente.infrastructure.meta.comentarios import ComentarioMeta, ComentarioStore, DisparadorStore, comentarios

URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="Definir TEST_POSTGRES_URL para probar con PostgreSQL")


def _comentario(prefijo, n=1):
    return ComentarioMeta(f"{prefijo}-{n}", "instagram", "ig1", "u1", "P1", "Género", datetime.now(UTC))


@pytest.fixture
async def prefijo():
    valor = f"t{uuid.uuid4().hex[:10]}"
    yield valor
    store = ComentarioStore(URL)
    await store.inicializar()
    async with store._engine.begin() as conn:
        await conn.execute(delete(comentarios).where(comentarios.c.comentario_id.like(f"{valor}-%")))
    await store.close()


async def test_crea_las_tablas_deduplica_y_conserva_el_orden(prefijo):
    store = ComentarioStore(URL)
    try:
        assert await store.guardar([_comentario(prefijo, 1), _comentario(prefijo, 2)]) == 2
        assert await store.guardar([_comentario(prefijo, 1)]) == 0
        assert (await store.reclamar()).comentario_id.startswith("t")  # puede haber filas ajenas pendientes
    finally:
        await store.close()


async def test_dos_procesos_no_reservan_el_mismo_envio(prefijo):
    a, b = ComentarioStore(URL), ComentarioStore(URL)
    try:
        await a.guardar([_comentario(prefijo)])
        await a.marcar(f"{prefijo}-1", "processing", "")
        await a.preparar(f"{prefijo}-1", "privado", "publico")
        resultados = await asyncio.gather(*(s.reservar(f"{prefijo}-1", "privado") for s in (a, b, a, b)))
        assert sorted(resultados) == [False, False, False, True]
    finally:
        await a.close()
        await b.close()


async def test_un_envio_reservado_pasa_a_revision_al_recuperar(prefijo):
    store = ComentarioStore(URL)
    try:
        await store.guardar([_comentario(prefijo)])
        await store.marcar(f"{prefijo}-1", "processing", "")
        await store.preparar(f"{prefijo}-1", "p", "q")
        assert await store.reservar(f"{prefijo}-1", "privado")
        await store.recuperar_interrumpidos()
        assert await store.estado(f"{prefijo}-1") == "review"
    finally:
        await store.close()


async def test_las_palabras_clave_conservan_su_json():
    id = f"t{uuid.uuid4().hex[:10]}"
    store = DisparadorStore(URL)
    try:
        d = Disparador(id, ("género", "salud mental"), "ficha_programa", {"programa": "Maestría en Género"}, "P1")
        await store.guardar(d)
        assert [x for x in await store.listar() if x.id == id] == [d]
    finally:
        await store.quitar(id)
        await store.close()
