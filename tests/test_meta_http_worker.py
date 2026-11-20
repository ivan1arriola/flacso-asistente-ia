import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from asistente.application.respuesta import Respuesta
from asistente.config import Settings
from asistente.infrastructure.meta.models import MetaCuenta, ResultadoEnvio
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.meta.http import create_app
from asistente.interfaces.meta.worker import ConsumidorMeta
from asistente.meta_container import MetaRuntime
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


async def test_http_verifica_y_guarda_antes_de_invocar_el_chat():
    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    chat = ChatFicticio()
    cliente = TransporteFicticio()
    cuenta = MetaCuenta('messenger', '123', 'token-ficticio', 'secreto-ficticio', 'verificar-ficticio', 'v26.0')
    consumidor = ConsumidorMeta(chat, store, {'messenger': cliente}, enviar=True)
    consumidor.iniciar = lambda: None  # El test ejecuta cada paso determinísticamente.

    async def noop():
        pass

    app_chat = SimpleNamespace(start=noop, close=noop)
    runtime = MetaRuntime(app_chat, store, {'messenger': cuenta}, {'messenger': cliente}, consumidor)
    app = create_app(Settings(_env_file=None), runtime)
    evento_json = {
        'object': 'page', 'entry': [{'id': '123', 'messaging': [{
            'sender': {'id': '456'}, 'recipient': {'id': '123'},
            'timestamp': int(datetime.now(UTC).timestamp() * 1000),
            'message': {'mid': 'mid-ficticio', 'text': 'hola'},
        }]}],
    }
    body = json.dumps(evento_json).encode()
    firma = 'sha256=' + hmac.new(b'secreto-ficticio', body, hashlib.sha256).hexdigest()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://prueba') as http:
            assert (await http.get('/meta/messenger/webhook', params={
                'hub.mode': 'subscribe', 'hub.verify_token': 'verificar-ficticio', 'hub.challenge': '987',
            })).text == '987'
            assert (await http.post('/meta/messenger/webhook', content=body)).status_code == 403
            headers = {'X-Hub-Signature-256': firma}
            assert (await http.post('/meta/messenger/webhook', content=body, headers=headers)).json() == {'accepted': 1}
            assert not chat.llamadas and not cliente.enviados
            assert (await http.post('/meta/messenger/webhook', content=body, headers=headers)).json() == {'accepted': 0}
            await consumidor.paso()
            await consumidor.paso()
            assert len(chat.llamadas) == len(cliente.enviados) == 1
            assert chat.llamadas[0].conversation_id == 'messenger:123:456'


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


async def test_servicio_desactivado_no_construye_llm_ni_acepta_eventos():
    app = create_app(Settings(_env_file=None))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://prueba') as http:
            assert (await http.get('/')).json()['service'] == 'Asistente FLACSO Uruguay'
            assert (await http.get('/health')).status_code == 200
            assert (await http.get('/ready')).status_code == 503
            assert (await http.post('/meta/instagram/webhook', json={})).status_code == 404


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
