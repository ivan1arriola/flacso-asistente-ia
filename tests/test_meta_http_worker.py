from datetime import timedelta

import pytest

from asistente.application.respuesta import Respuesta
from asistente.infrastructure.meta.models import ResultadoEnvio
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.meta.worker import ConsumidorMeta
from test_meta_cola import evento


class ChatFicticio:
    def __init__(self, texto='Hola desde el chat neutral'):
        self.llamadas = []
        self.texto = texto

    async def responder(self, mensaje, *, preparar):
        self.llamadas.append(mensaje)
        await preparar(Respuesta(self.texto), None)


class TransporteFicticio:
    def __init__(self, *estados):
        self.estados = list(estados)
        self.enviados = []

    async def enviar(self, usuario, mensaje):
        self.enviados.append((usuario, mensaje))
        estado = self.estados.pop(0) if self.estados else 'enviada'
        return ResultadoEnvio(estado, 'id-ficticio' if estado == 'enviada' else '')

    async def close(self):
        pass


async def test_timeout_segunda_parte_no_reenvia_la_primera():
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    chat = ChatFicticio('a' * 3000)
    cliente = TransporteFicticio('enviada', 'incierta')
    consumidor = ConsumidorMeta(chat, store, {'messenger': cliente}, enviar=True)
    e = evento()
    try:
        await store.guardar_eventos([e])
        await consumidor.paso()
        await consumidor.paso()
        assert len(cliente.enviados) == 2
        assert await store.estado(e.key) == 'review'
        assert not await consumidor.paso()
        assert len(cliente.enviados) == 2
    finally:
        await store.close()


async def test_ventana_vencida_no_invoca_chat_ni_transportes_y_ensayo_no_envia():
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    chat, cliente = ChatFicticio(), TransporteFicticio()
    e = evento()
    consumidor = ConsumidorMeta(chat, store, {'messenger': cliente}, enviar=False,
                               ahora=lambda: e.occurred_at + timedelta(hours=25))
    try:
        await store.guardar_eventos([e])
        await consumidor.paso()
        assert await store.estado(e.key) == 'expired'
        assert not chat.llamadas and not cliente.enviados
        e2 = evento('m2')
        consumidor.ahora = lambda: e2.occurred_at
        await store.guardar_eventos([e2])
        await consumidor.paso()
        await consumidor.paso()
        assert await store.estado(e2.key) == 'simulated'
        assert len(chat.llamadas) == 1 and not cliente.enviados
    finally:
        await store.close()


async def test_fallo_al_guardar_confirmacion_de_envio_se_recupera_sin_atascar_ni_reenviar(monkeypatch):
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    chat, cliente = ChatFicticio(), TransporteFicticio()
    consumidor = ConsumidorMeta(chat, store, {'messenger': cliente}, enviar=True)
    e1, e2 = evento('m1'), evento('m2', user='u2')
    guardar = store.resultado_parte

    async def fallo_una_vez(*args):
        monkeypatch.setattr(store, 'resultado_parte', guardar)
        raise RuntimeError('fallo transitorio de persistencia')

    try:
        await store.guardar_eventos([e1, e2])
        await consumidor.paso()
        monkeypatch.setattr(store, 'resultado_parte', fallo_una_vez)
        with pytest.raises(RuntimeError):
            await consumidor.paso()
        assert len(cliente.enviados) == 1
        await consumidor.paso()
        assert await store.estado(e1.key) == 'review'
        assert (await store.partes(e1.key))[0]['status'] == 'uncertain'
        await consumidor.paso()
        assert await store.estado(e2.key) == 'done'
        assert len(cliente.enviados) == 2
    finally:
        await store.close()


async def test_chat_colgado_no_bloquea_el_consumidor_indefinidamente():
    import asyncio

    class ChatColgado:
        async def responder(self, mensaje, *, preparar):
            await asyncio.Event().wait()

    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    consumidor = ConsumidorMeta(ChatColgado(), store, {}, procesamiento_timeout=0.01)
    e = evento()
    try:
        await store.guardar_eventos([e])
        await consumidor.paso()
        assert await store.estado(e.key) == 'review'
    finally:
        await store.close()
