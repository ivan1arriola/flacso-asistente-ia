import json
from types import SimpleNamespace

import httpx

from asistente.application.respuesta import Opcion, Respuesta
from asistente.config import Settings
from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.models import MetaCuenta
from asistente.infrastructure.meta.seguridad import verificar_challenge, verificar_firma
from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.interfaces.meta.worker import ConsumidorMeta
from asistente.interfaces.presentacion import MensajeLista, MensajeTexto
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.meta_container import build_meta_runtime
from test_meta_cola import evento
from test_meta_http_worker import ChatFicticio, TransporteFicticio


def cuenta():
    return MetaCuenta('messenger', '123', 'token-ficticio', 'secreto-ficticio', 'verify-ficticio', 'v26.0')


def test_firma_y_verify_token_no_ascii_son_rechazados_sin_excepcion():
    assert not verificar_firma(b'{}', 'sha256=á', 'secreto-ficticio')
    assert verificar_challenge('subscribe', 'á', 'challenge', 'verify-ficticio') is None


async def test_transporte_requiere_message_id_string_y_no_sigue_redirecciones():
    async def handler(request):
        return httpx.Response(200, json={'message_id': {'dato': 'invalido'}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        cliente = MetaClient(cuenta(), http)
        assert (await cliente.enviar('456', MensajeTexto('hola'))).estado == 'incierta'

    llamadas = []

    async def redirect(request):
        llamadas.append(str(request.url))
        return httpx.Response(307, headers={'location': 'https://otro-host.test/secreto'})

    async with httpx.AsyncClient(transport=httpx.MockTransport(redirect), follow_redirects=True) as http:
        cliente = MetaClient(cuenta(), http)
        assert (await cliente.enviar('456', MensajeTexto('hola'))).estado == 'incierta'
        assert len(llamadas) == 1


async def test_lista_conserva_introduccion_y_botones_con_titulo_valido():
    class ChatConLista:
        async def responder(self, mensaje, *, preparar):
            await preparar(Respuesta('Estas son las propuestas:', (
                Opcion('Un programa con nombre muy largo para mostrar', 'programa-completo', detalle='Detalle'),
            )), None)

    store = MetaEventStore('sqlite+aiosqlite:///:memory:')
    enviados = []

    async def handler(request):
        enviados.append(json.loads(request.content))
        return httpx.Response(200, json={'message_id': f'id-{len(enviados)}'})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        cliente = MetaClient(cuenta(), http)
        consumidor = ConsumidorMeta(ChatConLista(), store, {'messenger': cliente}, enviar=True)
        try:
            await store.guardar_eventos([evento()])
            await consumidor.paso()
            await consumidor.paso()
            assert enviados[0]['message'] == {'text': 'Estas son las propuestas:'}
            elemento = enviados[1]['message']['attachment']['payload']['elements'][0]
            assert len(elemento['buttons'][0]['title']) <= 20
            assert elemento['buttons'][0]['payload'] == 'programa-completo'
        finally:
            await store.close()


async def test_modo_ensayo_no_usa_token_de_registro_institucional(tmp_path, monkeypatch):
    from asistente import meta_container
    vistos = []

    async def noop():
        pass

    def construir(settings):
        vistos.append(settings.flacso_inquiries_token.get_secret_value())
        return SimpleNamespace(agent=ChatFicticio(), start=noop, close=noop, store=None, api=None)

    monkeypatch.setattr(meta_container, 'build_application', construir)
    runtime = build_meta_runtime(Settings(
        _env_file=None, database_url=f'sqlite+aiosqlite:///{tmp_path / "ensayo.db"}',
        gemini_api_key='ficticia', flacso_inquiries_token='t' * 40,
        meta_messenger_enabled=True, meta_graph_api_version='v26.0',
        meta_messenger_page_id='123', meta_messenger_app_secret='secreto-ficticio',
        meta_verify_token='verify-ficticio', meta_send_enabled=False,
    ))
    try:
        assert vistos == ['']
        assert runtime.consumidor.enviar is False
    finally:
        await runtime.close()


def test_event_id_largo_tiene_clave_acotada_estable_y_separada_por_cuenta():
    c1 = cuenta()

    def payload(account):
        return {'object': 'page', 'entry': [{'id': account, 'messaging': [{
            'sender': {'id': '456'}, 'recipient': {'id': account},
            'timestamp': 1793548800000, 'message': {'mid': 'm' * 2000, 'text': 'hola'},
        }]}]}

    e1 = normalizar_eventos(payload('123'), c1)[0]
    assert len(e1.key) == 64 and e1.event_id == 'm' * 2000
    assert normalizar_eventos(payload('123'), c1)[0].key == e1.key
    c2 = MetaCuenta('messenger', '124', 'token', 'secret', 'verify', 'v26.0')
    assert normalizar_eventos(payload('124'), c2)[0].key != e1.key


def test_postback_sin_mid_y_dos_pulsaciones_no_se_pierden_ni_se_confunden():
    def entrada(timestamp, payload='sí', mid=None):
        postback = {'payload': payload}
        if mid is not None:
            postback['mid'] = mid
        return {'object': 'page', 'entry': [{'id': '123', 'messaging': [{
            'sender': {'id': '456'}, 'recipient': {'id': '123'},
            'timestamp': timestamp, 'postback': postback,
        }]}]}

    primero = normalizar_eventos(entrada(1793548800000), cuenta())
    assert len(primero) == 1
    assert primero[0].key == normalizar_eventos(entrada(1793548800000), cuenta())[0].key
    assert primero[0].key != normalizar_eventos(entrada(1793548801000), cuenta())[0].key
    con_mid = normalizar_eventos(entrada(1793548800000, mid='mensaje-con-botones'), cuenta())[0]
    otro_boton = normalizar_eventos(entrada(1793548800000, payload='corregir', mid='mensaje-con-botones'), cuenta())[0]
    assert con_mid.key != otro_boton.key
