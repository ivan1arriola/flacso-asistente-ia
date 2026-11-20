import hashlib
import hmac
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from asistente import meta_container
from asistente.application.respuestas import vistas
from asistente.config import Settings
from asistente.domain.comentarios import Disparador
from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.infrastructure.meta.models import MetaCuenta, PublicacionMeta
from asistente.interfaces.meta.http import create_app
from helpers import CORREO, RepoProgramas, ScriptLLM, armar, elegir, oferta, resumen
from test_meta_http_worker import TransporteFicticio

MAESTRIA = 'Maestría en Educación, Sociedad y Política'
SALUD = 'Diploma en Salud Mental, Subjetividad y Trabajo'
CONSERVACION = 'Diploma en Conservación Preventiva de Documentos Históricos'


def cargar(nombre):
    return json.loads((Path(__file__).parent / 'fixtures' / 'meta' / f'{nombre}.json').read_text(encoding='utf-8'))


@pytest.fixture
async def construir_runtime(tmp_path, monkeypatch):
    runtimes = []
    programas = RepoProgramas(
        [resumen(1, MAESTRIA, 'maestria'), resumen(2, SALUD, 'diploma'), resumen(3, CONSERVACION, 'diploma')],
        [oferta(1, MAESTRIA), oferta(2, SALUD, 'diploma'), oferta(3, CONSERVACION, 'diploma')],
    )

    async def noop():
        pass

    def construir(llm, evento, publicaciones=()):
        agente, _, _ = armar(llm, programas, correo=CORREO)
        cliente = TransporteFicticio()

        async def listar_publicaciones():
            return list(publicaciones), ''

        cliente.listar_publicaciones = listar_publicaciones
        monkeypatch.setattr(meta_container, 'MetaClient', lambda _: cliente)
        monkeypatch.setattr(meta_container, 'WordPressProgramasRepository', lambda _: programas)
        monkeypatch.setattr(meta_container, 'build_application', lambda _: SimpleNamespace(
            agent=agente, start=noop, close=noop,
        ))
        settings = Settings(
            _env_file=None, database_url=f'sqlite+aiosqlite:///{tmp_path / "meta.db"}',
            gemini_api_key='ficticia', meta_instagram_enabled=True, meta_graph_api_version='v26.0',
            meta_instagram_account_id=evento['recipient']['id'], meta_instagram_app_secret='secreto-ficticio',
            meta_verify_token='verify-ficticio', meta_instagram_access_token='token-ficticio',
            meta_send_enabled=True, meta_comentarios_enabled=False,
        )
        runtime = meta_container.build_meta_runtime(settings)
        runtime.consumidor.ahora = lambda: datetime.fromtimestamp(evento['timestamp'] / 1000, UTC)
        runtimes.append(runtime)
        return create_app(settings, runtime), runtime, cliente

    yield construir
    for runtime in runtimes:
        await runtime.close()


@pytest.mark.parametrize('caso,archivo,titulo', [
    ('compartida', 'instagram_publicacion_compartida', MAESTRIA),
    ('historia_info', 'instagram_respuesta_historia', SALUD),
    ('historia_modalidad', 'instagram_respuesta_historia', CONSERVACION),
    ('anuncio', 'instagram_anuncio_click_to_direct', SALUD),
    ('anuncio_postback', 'instagram_anuncio_click_to_direct', SALUD),
    ('sin_programa', 'instagram_publicacion_compartida', 'Convocatoria a la próxima cohorte'),
    ('solo_titulo', 'instagram_publicacion_compartida', 'Convocatoria a la próxima cohorte'),
    ('foto', 'instagram_publicacion_compartida', ''),
])
async def test_referencias_desde_webhook_hasta_respuesta(construir_runtime, caso, archivo, titulo):
    payload = cargar(archivo)
    entrada = payload['entry'][0]['messaging'][0]
    mensaje = entrada['message']
    llm = ScriptLLM()
    if caso == 'compartida':
        mensaje['attachments'][0]['payload']['title'] = f'Nueva convocatoria: {titulo}'
    elif caso == 'historia_info':
        mensaje['text'] = 'Información'
    elif caso == 'historia_modalidad':
        mensaje['text'] = 'consulta sobre la presencialidad,'
        llm = ScriptLLM(elegir('ficha_programa', aspecto='modalidad'))
    elif caso == 'anuncio':
        mensaje['referral']['ads_context_data']['ad_title'] = f'Inscripciones al {titulo}'
        llm = ScriptLLM(elegir('ficha_programa'))
    elif caso == 'anuncio_postback':
        anuncio = mensaje['referral']
        anuncio['ads_context_data'] = {'post_id': '18100000000000001'}
        entrada['postback'] = {'referral': anuncio, 'payload': 'GET_STARTED'}
        del entrada['message']
    elif caso == 'solo_titulo':
        mensaje['text'] = '¿Cómo me comunico con FLACSO?'
        llm = ScriptLLM(elegir('contacto'))
    elif caso == 'foto':
        mensaje['attachments'][0]['type'] = 'image'
    app, runtime, cliente = construir_runtime(llm, entrada)
    assert runtime.comentarios is None
    if caso.startswith('historia'):
        await runtime.disparadores.guardar(Disparador(
            'historia', (), 'ficha_programa', {'programa': titulo}, mensaje['reply_to']['story']['id'],
        ))
    elif caso == 'anuncio_postback':
        await runtime.disparadores.guardar(Disparador(
            'publicacion', (), 'ficha_programa', {'programa': titulo}, anuncio['ads_context_data']['post_id'],
        ))

    cuerpo = json.dumps(payload).encode()
    firma = hmac.new(b'secreto-ficticio', cuerpo, hashlib.sha256).hexdigest()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://prueba') as http:
        respuesta = await http.post('/meta/instagram/webhook', content=cuerpo,
                                   headers={'X-Hub-Signature-256': f'sha256={firma}'})
    assert respuesta.json() == {'accepted': int(caso != 'foto')}
    assert not cliente.enviados
    if caso == 'foto':
        assert not await runtime.consumidor.paso()
        return

    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    textos = [m.texto for _, m in cliente.enviados if hasattr(m, 'texto')]
    if caso == 'sin_programa':
        assert vistas.TEXTO_REFERENCIA_ACLARAR in textos
        assert any(m.opciones for _, m in cliente.enviados if hasattr(m, 'opciones'))
    elif caso == 'solo_titulo':
        assert any(CORREO in texto for texto in textos)
    else:
        assert any(titulo in texto for texto in textos)
    if caso == 'historia_modalidad':
        assert any('Modalidad: Virtual' in texto for texto in textos)
        [(_, prompt, turns)] = llm.llamadas
        assert f'Programa en foco: «{titulo}»' in prompt
        assert [turn.text for turn in turns][-2:] == [
            f'(respondió a la historia de «{titulo}»)', mensaje['text'],
        ]
    elif caso in ('anuncio', 'solo_titulo'):
        [(_, prompt, turns)] = llm.llamadas
        origen = f'llegó desde el anuncio «{titulo}»' if caso == 'anuncio' else f'compartió la publicación de «{titulo}»'
        assert [turn.text for turn in turns][-2:] == [f'({origen})', mensaje['text']]
        assert ('Programa en foco:' in prompt) == (caso == 'anuncio')
    else:
        assert llm.cantidad == 0


async def test_referencia_sin_epigrafe_del_webhook_usa_publicacion_de_graph(construir_runtime):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    adjunto = entrada['message']['attachments'][0]['payload']
    del adjunto['title']
    publicaciones = [PublicacionMeta(adjunto['ig_post_media_id'], MAESTRIA, '', '', '')]
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada, publicaciones)
    await runtime.store.guardar_eventos(normalizar_eventos(payload, runtime.cuentas['instagram']))
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any(MAESTRIA in m.texto for _, m in cliente.enviados if hasattr(m, 'texto'))
    assert llm.cantidad == 0


@pytest.mark.parametrize('ruta', ['message', 'evento', 'postback'])
def test_normaliza_tres_rutas_de_anuncio_y_conserva_ids(ruta):
    payload = cargar('instagram_anuncio_click_to_direct')
    entrada = payload['entry'][0]['messaging'][0]
    anuncio = entrada['message']['referral']
    anuncio['ads_context_data']['post_id'] = '18100000000000001'
    if ruta != 'message':
        del entrada['message']
        if ruta == 'postback':
            entrada['postback'] = {'referral': anuncio}
        else:
            entrada['referral'] = anuncio
    cuenta = MetaCuenta('instagram', entrada['recipient']['id'], '', '', '', '')
    [evento] = normalizar_eventos(payload, cuenta)
    assert evento.referencia_tipo == 'anuncio'
    assert evento.referencia_id == anuncio['ad_id']
    assert evento.referencia_post_id == '18100000000000001'
    assert evento.referencia_ref == anuncio['ref']
    assert evento.referencia_titulo == 'Inscripciones al diploma'
    assert evento.text == ('Quiero información sobre el diploma.' if ruta == 'message' else '')
    assert normalizar_eventos(payload, cuenta) == [evento]


def test_reel_de_instagram_en_messenger_sin_texto():
    payload = cargar('messenger_reel_instagram_compartido')
    cuenta = MetaCuenta('messenger', payload['entry'][0]['id'], '', '', '', '')
    [evento] = normalizar_eventos(payload, cuenta)
    assert evento.referencia_tipo == 'reel'
    assert evento.referencia_titulo == 'Conocé la propuesta académica'
    assert evento.text == ''


@pytest.mark.parametrize('tipo,tipo_esperado', [('share', 'publicacion'), ('story_mention', 'mencion_historia')])
def test_adjunto_con_solo_url_es_una_referencia(tipo, tipo_esperado):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['attachments'] = [{'type': tipo, 'payload': {'url': 'https://cdn.example.test/recurso'}}]
    cuenta = MetaCuenta('instagram', entrada['recipient']['id'], '', '', '', '')
    [evento] = normalizar_eventos(payload, cuenta)
    assert (evento.referencia_tipo, evento.referencia_id, evento.referencia_titulo) == (tipo_esperado, '', '')
    assert evento.text == ''
