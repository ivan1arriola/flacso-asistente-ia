"""Drenado ordenado: al cerrar, los consumidores esperan el paso en curso y, si se pasa el plazo, lo cancelan."""

import asyncio
import time
from datetime import UTC, datetime

import pytest

from asistente.application.respuesta import Respuesta
from asistente.infrastructure.meta.comentarios import ComentarioStore
from asistente.infrastructure.meta.models import EventoMeta
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.meta.comentarios import ConsumidorComentarios
from asistente.interfaces.meta.worker import ConsumidorMeta
from dobles_comentarios import _comentario


def _evento():
    return EventoMeta(key="messenger:p1:message:m1", event_id="m1", channel="messenger", account_id="p1",
                      user_id="u1", text="consulta ficticia", occurred_at=datetime.now(UTC))


class ChatLento:
    def __init__(self, demora):
        self.demora, self.empezo = demora, asyncio.Event()

    async def responder(self, mensaje, *, preparar):
        self.empezo.set()
        await asyncio.sleep(self.demora)
        await preparar(Respuesta("listo"), None)


class ChatColgado(ChatLento):
    async def responder(self, mensaje, *, preparar):
        self.empezo.set()
        await asyncio.Event().wait()


@pytest.fixture
async def bandeja():
    store = MetaEventStore("sqlite+aiosqlite:///:memory:")
    yield store
    await store.close()


async def test_cerrar_consumidor_de_mensajes_cuando_el_paso_termina_a_tiempo_lo_deja_completo(bandeja):
    chat = ChatLento(0.2)
    consumidor = ConsumidorMeta(chat, bandeja, {}, pausa=0.01)
    consumidor.iniciar()
    await bandeja.guardar_eventos([_evento()])
    await asyncio.wait_for(chat.empezo.wait(), 2)
    await consumidor.close(espera=5)
    assert await bandeja.estado(_evento().key) == "prepared"
    assert not consumidor.activo()


async def test_cerrar_consumidor_de_mensajes_cuando_pasa_el_plazo_cancela_y_el_mensaje_va_a_review(bandeja):
    chat = ChatColgado(0)
    consumidor = ConsumidorMeta(chat, bandeja, {}, pausa=0.01, procesamiento_timeout=60)
    consumidor.iniciar()
    await bandeja.guardar_eventos([_evento()])
    await asyncio.wait_for(chat.empezo.wait(), 2)
    inicio = time.monotonic()
    await consumidor.close(espera=0.05)
    assert time.monotonic() - inicio < 2 and not consumidor.activo()
    assert await bandeja.estado(_evento().key) == "processing"
    await bandeja.recuperar_interrumpidos()  # lo que hace runtime.start() al arrancar la integración nueva
    assert await bandeja.estado(_evento().key) == "review"


async def test_cerrar_consumidor_de_mensajes_cuando_nunca_arranco_no_hace_nada(bandeja):
    consumidor = ConsumidorMeta(ChatLento(0), bandeja, {})
    await consumidor.close()
    assert not consumidor.activo() and consumidor._tarea is None


async def test_cerrar_consumidor_de_mensajes_cuando_se_vuelve_a_iniciar_atiende_de_nuevo(bandeja):
    consumidor = ConsumidorMeta(ChatLento(0), bandeja, {}, pausa=0.01)
    consumidor.iniciar()
    await consumidor.close()
    consumidor.iniciar()
    assert consumidor.activo()
    await consumidor.close()


# --- Comentarios -------------------------------------------------------------------------------------


class AtenderLento:
    def __init__(self, demora):
        self.demora, self.empezo = demora, asyncio.Event()

    async def ejecutar(self, comentario, *, preparar):
        self.empezo.set()
        if self.demora is None:
            await asyncio.Event().wait()
        await asyncio.sleep(self.demora)
        return None


@pytest.fixture
async def comentarios(tmp_path):
    store = ComentarioStore(f"sqlite+aiosqlite:///{tmp_path / 'c.db'}")
    await store.guardar([_comentario()])
    yield store
    await store.close()


async def test_cerrar_consumidor_de_comentarios_cuando_el_paso_termina_a_tiempo_lo_deja_resuelto(comentarios):
    atender = AtenderLento(0.2)
    consumidor = ConsumidorComentarios(atender, comentarios, {}, sesiones=None, pausa=0.01)
    consumidor.iniciar()
    await asyncio.wait_for(atender.empezo.wait(), 2)
    await consumidor.close(espera=5)
    assert await comentarios.estado("c1") == "ignored" and consumidor._tarea is None


async def test_cerrar_consumidor_de_comentarios_cuando_pasa_el_plazo_cancela_y_el_comentario_va_a_review(comentarios):
    atender = AtenderLento(None)
    consumidor = ConsumidorComentarios(atender, comentarios, {}, sesiones=None, pausa=0.01, procesamiento_timeout=60)
    consumidor.iniciar()
    await asyncio.wait_for(atender.empezo.wait(), 2)
    await consumidor.close(espera=0.05)
    assert await comentarios.estado("c1") == "processing"
    await comentarios.recuperar_interrumpidos()
    assert await comentarios.estado("c1") == "review"


async def test_cerrar_consumidor_de_comentarios_cuando_nunca_arranco_no_hace_nada(comentarios):
    consumidor = ConsumidorComentarios(AtenderLento(0), comentarios, {}, sesiones=None)
    await consumidor.close()
    assert consumidor._tarea is None


async def test_cerrar_consumidor_de_comentarios_cuando_se_vuelve_a_iniciar_atiende_de_nuevo(comentarios):
    consumidor = ConsumidorComentarios(AtenderLento(0), comentarios, {}, sesiones=None, pausa=0.01)
    consumidor.iniciar()
    await consumidor.close()
    consumidor.iniciar()
    assert consumidor._tarea is not None
    await consumidor.close()


# --- MetaRuntime: orden de cierre y drenado en paralelo --------------------------------------------------


class Recurso:
    def __init__(self, nombre, orden, demora=0.0, falla=False):
        self.nombre, self.orden, self.demora, self.falla = nombre, orden, demora, falla

    async def close(self, espera=None):
        self.orden.append(f"empieza:{self.nombre}")
        await asyncio.sleep(self.demora)
        self.orden.append(f"termina:{self.nombre}")
        if self.falla:
            raise RuntimeError("no cierra")


def _runtime(orden, **kw):
    from asistente.meta_container import MetaRuntime

    return MetaRuntime(Recurso("aplicacion", orden), Recurso("store", orden), {}, {}, kw.pop("consumidor"), **kw)


async def test_cerrar_runtime_cuando_hay_consumidores_los_drena_antes_que_publicaciones_y_la_base():
    orden: list[str] = []
    runtime = _runtime(orden, consumidor=Recurso("mensajes", orden, 0.05),
                       consumidor_comentarios=Recurso("comentarios", orden, 0.05),
                       publicaciones=Recurso("publicaciones", orden))
    await runtime.close()
    assert orden[:2] == ["empieza:mensajes", "empieza:comentarios"]  # en paralelo, no uno tras otro
    assert orden.index("empieza:publicaciones") > orden.index("termina:comentarios")
    assert orden[-1] == "termina:store"


async def test_detener_consumidores_cuando_uno_falla_lo_registra_y_sigue(caplog):
    orden: list[str] = []
    runtime = _runtime(orden, consumidor=Recurso("mensajes", orden, falla=True))
    await runtime.detener_consumidores()
    assert "Error al detener un consumidor Meta (RuntimeError)" in caplog.text
