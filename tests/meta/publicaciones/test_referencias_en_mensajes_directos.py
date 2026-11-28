import hashlib
import hmac
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from asistente import meta_container
from asistente.application.llm import Message
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
from asistente.application.respuestas import vistas
from asistente.config import Settings
from asistente.domain.comentarios import Disparador
from asistente.domain.consulta_informacion import EtapaInformacion
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.infrastructure.meta.models import MetaCuenta, PublicacionMeta
from asistente.infrastructure.meta.publicaciones import codigo_de_publicacion
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.interfaces.meta.http import create_app
from asistente.interfaces.meta.worker import codificar
from asistente.interfaces.presentacion import MensajeBotones, MensajeLista, MensajeRespuestasRapidas
from helpers import CORREO, DATOS, RepoProgramas, ScriptLLM, armar, elegir, oferta, resumen
from dobles_meta import TransporteFicticio

MAESTRIA = 'Maestría en Educación, Sociedad y Política'
SALUD = 'Diploma en Salud Mental, Subjetividad y Trabajo'
CONSERVACION = 'Diploma en Conservación Preventiva de Documentos Históricos'


def cargar(nombre):
    return json.loads((Path(__file__).parents[2] / 'fixtures' / 'meta' / f'{nombre}.json').read_text(encoding='utf-8'))


@pytest.fixture
async def construir_runtime(tmp_path, monkeypatch):
    runtimes = []
    programas = RepoProgramas(
        [resumen(1, MAESTRIA, 'maestria'), resumen(2, SALUD, 'diploma'), resumen(3, CONSERVACION, 'diploma')],
        [oferta(1, MAESTRIA), oferta(2, SALUD, 'diploma'), oferta(3, CONSERVACION, 'diploma')],
    )

    async def noop():
        pass

    def construir(llm, evento, publicaciones=(), *, abierta=True):
        url = f'sqlite+aiosqlite:///{tmp_path / "meta.db"}'
        sesiones = SqlSessionStore(url)
        programas._ofertas[2] = oferta(2, SALUD, 'diploma', abierta=abierta)
        agente, _, _ = armar(llm, programas, correo=CORREO, store=sesiones)
        cliente = TransporteFicticio()

        async def obtener_publicacion(identificador, *, por_codigo=False):
            return next((p for p in publicaciones if identificador == (
                codigo_de_publicacion(p.permalink, solo_enlace=True) if por_codigo else p.id
            )), None)

        cliente.obtener_publicacion = obtener_publicacion
        monkeypatch.setattr(meta_container, 'MetaClient', lambda _: cliente)
        monkeypatch.setattr(meta_container, 'WordPressProgramasRepository', lambda _: programas)
        monkeypatch.setattr(meta_container, 'build_application', lambda _: SimpleNamespace(
            agent=agente, start=noop, close=sesiones.close, store=sesiones, sesiones=sesiones, api=None,
        ))
        settings = Settings(
            _env_file=None, database_url=url,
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
    assert respuesta.json() == {'accepted': 1}
    assert not cliente.enviados

    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    textos = [m.texto for _, m in cliente.enviados if hasattr(m, 'texto')]
    if caso == 'foto':
        assert vistas.TEXTO_ADJUNTO_SIN_TEXTO in textos
        assert any(m.opciones for _, m in cliente.enviados if hasattr(m, 'opciones'))
    elif caso == 'sin_programa':
        assert vistas.TEXTO_REFERENCIA_ACLARAR in textos
        assert any(m.opciones for _, m in cliente.enviados if hasattr(m, 'opciones'))
    elif caso == 'solo_titulo':
        assert any(CORREO in texto for texto in textos)
    else:
        assert any(titulo in texto for texto in textos)
    if caso == 'historia_modalidad':
        assert any('Modalidad: Virtual' in texto for texto in textos)
        [(_, _, turns)] = llm.llamadas
        assert f'Programa en foco: «{titulo}»' in turns[-1].text
        assert turns[-2].text == f'(respondió a la historia de «{titulo}»)'
        assert turns[-1].text.startswith(mensaje['text'] + '\n')
    elif caso in ('anuncio', 'solo_titulo'):
        [(_, _, turns)] = llm.llamadas
        origen = f'llegó desde el anuncio «{titulo}»' if caso == 'anuncio' else f'compartió la publicación de «{titulo}»'
        assert turns[-2].text == f'({origen})'
        assert turns[-1].text.startswith(mensaje['text'] + '\n')
        assert ('Programa en foco:' in turns[-1].text) == (caso == 'anuncio')
    else:
        assert llm.cantidad == 0


async def test_adjunto_repetido_se_avisa_una_sola_vez_y_sin_ia(construir_runtime):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['attachments'][0]['type'] = 'image'
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada)
    [primero] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    segundo = replace(primero, key=f'{primero.key}-2', event_id='mid.otro')
    await runtime.store.guardar_eventos([primero])
    assert await runtime.consumidor.paso() and await runtime.consumidor.paso()
    await runtime.store.guardar_eventos([segundo])
    cliente.enviados.clear()
    assert await runtime.consumidor.paso()
    assert not await runtime.consumidor.paso()
    assert not cliente.enviados and llm.cantidad == 0
    assert await runtime.store.estado(segundo.key) == 'done'


@pytest.mark.parametrize('con_disparador', [False, True])
async def test_anuncio_sin_texto_se_responde_tras_la_tolerancia_con_ficha_o_menu(construir_runtime, con_disparador):
    payload = cargar('instagram_anuncio_click_to_direct')
    entrada = payload['entry'][0]['messaging'][0]
    anuncio = entrada.pop('message')['referral']
    entrada['referral'] = anuncio
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada)
    if con_disparador:
        await runtime.disparadores.guardar(
            Disparador('anuncio', (), 'ficha_programa', {'programa': SALUD}, anuncio['ad_id']))
    ts = runtime.consumidor.ahora()
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])
    assert not await runtime.consumidor.paso()
    runtime.consumidor.ahora = lambda: ts + timedelta(seconds=11)
    assert await runtime.consumidor.paso() and await runtime.consumidor.paso()
    textos = [m.texto for _, m in cliente.enviados if hasattr(m, 'texto')]
    if con_disparador:
        assert any(SALUD in t for t in textos)
    else:
        assert vistas.TEXTO_REFERENCIA_ACLARAR in textos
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


@pytest.mark.parametrize('texto', ['precios', 'aranceles', '¿cuánto cuesta?'])
async def test_precio_con_referencia_inicia_pedido_por_correo(construir_runtime, texto):
    payload = cargar('instagram_respuesta_historia')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = texto
    llm = ScriptLLM(elegir('pedir_informacion'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    historia_id = entrada['message']['reply_to']['story']['id']
    await runtime.disparadores.guardar(Disparador('historia', (), 'ficha_programa', {'programa': SALUD}, historia_id))
    await runtime.store.guardar_eventos(normalizar_eventos(payload, runtime.cuentas['instagram']))
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any(SALUD in m.texto and 'nombre' in m.texto.lower() for _, m in cliente.enviados)
    [(_, _, turns)] = llm.llamadas
    assert f'Programa en foco: «{SALUD}»' in turns[-1].text
    assert turns[-1].text.startswith(texto + '\n')


@pytest.mark.parametrize('menu_previo', [False, True])
async def test_pedir_informacion_en_historia_conserva_el_foco_y_el_origen(construir_runtime, menu_previo):
    payload = cargar('instagram_respuesta_historia')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = 'Pedir información'
    llm = ScriptLLM(elegir('pedir_informacion'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    historia_id = entrada['message']['reply_to']['story']['id']
    await runtime.disparadores.guardar(Disparador('historia', (), 'ficha_programa', {'programa': SALUD}, historia_id))
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.aplicacion.sesiones.save(evento.conversation_id, Sesion(
        estado=EstadoConversacion(foco=Foco(Categoria.OFERTA, 1, MAESTRIA)),
        opciones=vistas.MENU_INICIAL if menu_previo else (),
    ))
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any(SALUD in m.texto and 'necesitamos estos datos' in m.texto for _, m in cliente.enviados)
    [(_, _, turns)] = llm.llamadas
    assert turns[-2].text == f'(respondió a la historia de «{SALUD}»)'
    assert f'Programa en foco: «{SALUD}»' in turns[-1].text


async def test_precio_de_historia_sin_resolver_pide_programa_y_descarta_el_foco_anterior(construir_runtime):
    payload = cargar('instagram_respuesta_historia')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = 'precios'
    llm = ScriptLLM(elegir('pedir_informacion'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    sesiones = runtime.aplicacion.sesiones
    await sesiones.save(evento.conversation_id, Sesion(
        estado=EstadoConversacion(foco=Foco(Categoria.OFERTA, 1, MAESTRIA)),
        history=[Message(role='user', text=MAESTRIA), Message(role='assistant', text=MAESTRIA)],
    ))
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any('¿De qué programa desea recibir más información' in m.texto for _, m in cliente.enviados)
    estado = (await sesiones.load(evento.conversation_id)).estado
    assert estado.foco is None
    assert estado.informacion.etapa is EtapaInformacion.ELIGIENDO_PROGRAMA
    assert estado.informacion.programa is None
    [(_, _, turns)] = llm.llamadas
    assert turns[-2].text == '(respondió a la historia)'
    assert all(MAESTRIA not in turno.text for turno in turns)


@pytest.mark.parametrize('abierta', [True, False])
async def test_pedido_desde_historia_muestra_carta_solo_con_inscripcion_abierta(construir_runtime, tmp_path, abierta):
    payload = cargar('instagram_respuesta_historia')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = 'precios'
    llm = ScriptLLM(elegir('pedir_informacion', **DATOS))
    _, runtime, cliente = construir_runtime(llm, entrada, abierta=abierta)
    historia_id = entrada['message']['reply_to']['story']['id']
    await runtime.disparadores.guardar(Disparador('historia', (), 'ficha_programa', {'programa': SALUD}, historia_id))
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    boton = next(o for _, m in cliente.enviados for o in getattr(m, 'opciones', ()) if o.titulo == 'Sí, enviar')
    valor_legado = 'Sí, confirmo el envío'
    with closing(sqlite3.connect(tmp_path / 'meta.db')) as conn, conn:
        conn.execute(
            "INSERT INTO meta_inbox (event_key, event_id, channel, account_id, user_id, text, occurred_at, status, codigo) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', '')",
            ('previo-sin-tipo', 'previo-sin-tipo', evento.channel, evento.account_id, evento.user_id,
             valor_legado, evento.occurred_at.replace(tzinfo=None).isoformat(sep=' ')),
        )
    cliente.enviados.clear()
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any('verifique sus datos' in m.texto for _, m in cliente.enviados)

    for i, valor in enumerate((valor_legado, boton.valor), start=1):
        entrada['message'] = {'mid': f'confirmar-{i}', 'text': boton.titulo, 'quick_reply': {'payload': valor}}
        [pulsacion] = normalizar_eventos(payload, runtime.cuentas['instagram'])
        await runtime.store.guardar_eventos([pulsacion])
        cliente.enviados.clear()
        assert await runtime.consumidor.paso()
        assert await runtime.consumidor.paso()
        assert not any('quedó registrada' in m.texto for _, m in cliente.enviados)

    vigente = next(o for _, m in cliente.enviados for o in getattr(m, 'opciones', ()) if o.titulo == 'Sí, enviar')
    entrada['message'] = {'mid': 'confirmar-actual', 'text': valor_legado}
    if abierta:
        entrada['message']['quick_reply'] = {'payload': vigente.valor}
    [pulsacion] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([pulsacion])
    cliente.enviados.clear()
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any('quedó registrada' in m.texto for _, m in cliente.enviados)
    enlaces = [o.url for _, m in cliente.enviados for o in getattr(m, 'opciones', ()) if o.url]
    assert enlaces == ([
        'https://flacso.edu.uy/2/carta?utm_source=instagram&utm_medium=dm&utm_campaign=asistente_ia&utm_content=carta'
    ] if abierta else [])


@pytest.mark.parametrize('desfase_ms', [-100, 1])
@pytest.mark.parametrize('referral_primero', [True, False])
@pytest.mark.parametrize('referencia_en_mensaje', [True, False])
async def test_referral_independiente_atribuye_un_solo_turno(
    construir_runtime, referral_primero, referencia_en_mensaje, desfase_ms,
):
    payload = cargar('instagram_anuncio_click_to_direct')
    entrada = payload['entry'][0]['messaging'][0]
    anuncio = entrada['message'].pop('referral')
    anuncio['ads_context_data']['ad_title'] = SALUD
    referral = {**entrada, 'referral': anuncio, 'timestamp': entrada['timestamp'] + desfase_ms}
    del referral['message']
    entrada['message']['text'] = 'info'
    if referencia_en_mensaje:
        entrada['message']['referral'] = anuncio
    _, runtime, cliente = construir_runtime(ScriptLLM(), entrada)

    def normalizados(item):
        payload['entry'][0]['messaging'] = [item]
        return normalizar_eventos(payload, runtime.cuentas['instagram'])

    primero, segundo = (referral, entrada) if referral_primero else (entrada, referral)
    for item in (primero, segundo):
        eventos = normalizados(item)
        assert await runtime.store.guardar_eventos(eventos) == 1
        assert await runtime.store.guardar_eventos(eventos) == 0
        if referral_primero and item is referral:
            assert not await runtime.consumidor.paso()

    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert not await runtime.consumidor.paso()
    assert any(SALUD in m.texto for _, m in cliente.enviados)
    [mensaje] = normalizados(entrada)
    assert {p['event_key'] for p in await runtime.store.partes(mensaje.key)} == {mensaje.key}
    [atribucion] = normalizados(referral)
    assert not await runtime.store.partes(atribucion.key)


async def test_referral_ignora_mensaje_previo_terminado_y_vincula_al_pendiente(construir_runtime):
    payload = cargar('instagram_anuncio_click_to_direct')
    entrada = payload['entry'][0]['messaging'][0]
    anuncio = entrada['message'].pop('referral')
    anuncio['ads_context_data']['ad_title'] = SALUD
    ts = entrada['timestamp']

    m0 = {**entrada, 'timestamp': ts - 2000, 'message': {'mid': 'mid.m0', 'text': 'hola'}}
    referral = {**entrada, 'timestamp': ts, 'referral': anuncio}
    del referral['message']
    m1 = {**entrada, 'timestamp': ts + 1000, 'message': {'mid': 'mid.m1', 'text': 'info'}}

    _, runtime, cliente = construir_runtime(ScriptLLM(), entrada)

    def normalizados(item):
        payload['entry'][0]['messaging'] = [item]
        return normalizar_eventos(payload, runtime.cuentas['instagram'])

    await runtime.store.guardar_eventos(normalizados(m0))
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    cliente.enviados.clear()

    await runtime.store.guardar_eventos(normalizados(referral))
    await runtime.store.guardar_eventos(normalizados(m1))
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any(SALUD in m.texto for _, m in cliente.enviados if hasattr(m, 'texto'))


@pytest.mark.parametrize('falla_outbox', [False, True])
async def test_referencia_preserva_la_opcion_previa_hasta_preparar_outbox(
    construir_runtime, monkeypatch, falla_outbox,
):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['attachments'][0]['payload']['title'] = MAESTRIA
    entrada['message']['text'] = '2' if not falla_outbox else '¿Es presencial?'
    llm = ScriptLLM(elegir('ficha_programa', aspecto='modalidad'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    eventos = normalizar_eventos(payload, runtime.cuentas['instagram'])
    [evento] = eventos
    sesiones = runtime.aplicacion.sesiones
    anterior = Sesion(
        estado=EstadoConversacion(foco=Foco(Categoria.OFERTA, 2, SALUD, '')),
        history=[Message(role='assistant', text='¿Cuál de estas opciones?')],
        opciones=(Opcion(MAESTRIA), Opcion(CONSERVACION)),
    )
    await sesiones.save(evento.conversation_id, anterior)
    if falla_outbox:
        guardar_en = sesiones.guardar_en

        async def fallar_despues_de_guardar(conn, clave, sesion):
            await guardar_en(conn, clave, sesion)
            raise RuntimeError('interrupción antes de confirmar el turno')

        monkeypatch.setattr(sesiones, 'guardar_en', fallar_despues_de_guardar)
    await runtime.store.guardar_eventos(eventos)
    assert await runtime.consumidor.paso()
    [(_, _, turns)] = llm.llamadas
    if falla_outbox:
        assert f'Programa en foco: «{MAESTRIA}»' in turns[-1].text
        assert await runtime.store.estado(evento.key) == 'review'
        assert await sesiones.load(evento.conversation_id) == anterior
        assert not await runtime.store.partes(evento.key)
        assert not await runtime.consumidor.paso()
        assert not cliente.enviados
    else:
        assert turns[-1].text.startswith('2\n')
        assert f'Programa en foco: «{MAESTRIA}»' in turns[-1].text
        assert await runtime.store.estado(evento.key) == 'prepared'
        assert (await sesiones.load(evento.conversation_id)).history[-1].role == 'assistant'


@pytest.mark.parametrize('ruta', ['p', 'reel', 'tv'])
@pytest.mark.parametrize('por_disparador', [True, False])
async def test_share_con_solo_permalink_llega_a_la_ficha(construir_runtime, ruta, por_disparador):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    permalink = f'https://www.instagram.com/{ruta}/Codigo_-1/'
    entrada['message']['attachments'] = [{'type': 'share', 'payload': {'url': permalink + '?igsh=ficticio'}}]
    publicacion = PublicacionMeta('456', '' if por_disparador else MAESTRIA, permalink, '', '')
    _, runtime, cliente = construir_runtime(ScriptLLM(), entrada, [publicacion])
    if por_disparador:
        await runtime.disparadores.guardar(Disparador('publicacion', (), 'ficha_programa', {'programa': MAESTRIA}, '456'))
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    assert not evento.referencia_id and evento.referencia_codigo == 'Codigo_-1'
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any(MAESTRIA in m.texto for _, m in cliente.enviados)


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


def test_reel_compartido_en_messenger_cuando_no_tiene_texto_es_referencia():
    payload = cargar('messenger_reel_instagram_compartido')
    cuenta = MetaCuenta('messenger', payload['entry'][0]['id'], '', '', '', '')
    [evento] = normalizar_eventos(payload, cuenta)
    assert evento.referencia_tipo == 'reel'
    assert evento.referencia_titulo == 'Conocé la propuesta académica'
    assert evento.text == ''


def test_adjunto_cuando_trae_solo_url_es_publicacion_sin_id_ni_titulo():
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['attachments'] = [{'type': 'share', 'payload': {'url': 'https://cdn.example.test/recurso'}}]
    cuenta = MetaCuenta('instagram', entrada['recipient']['id'], '', '', '', '')
    [evento] = normalizar_eventos(payload, cuenta)
    assert (evento.referencia_tipo, evento.referencia_id, evento.referencia_titulo) == ('publicacion', '', '')
    assert evento.text == ''


@pytest.mark.parametrize('texto', [None, '', '  ', 'info'])
def test_mencion_en_historia_solo_se_atiende_con_texto(texto):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    if texto is not None:
        entrada['message']['text'] = texto
    entrada['message']['attachments'] = [
        {'type': 'story_mention', 'payload': {'url': 'https://cdn.example.test/recurso'}},
    ]
    cuenta = MetaCuenta('instagram', entrada['recipient']['id'], '', '', '', '')
    eventos = normalizar_eventos(payload, cuenta)
    if texto and texto.strip():
        [evento] = eventos
        assert evento.referencia_tipo == 'mencion_historia' and evento.text == texto
    else:
        assert eventos == []


async def test_reel_con_reel_video_id_usa_su_disparador(construir_runtime):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['attachments'] = [{'type': 'ig_reel', 'payload': {'reel_video_id': '456'}}]
    _, runtime, cliente = construir_runtime(ScriptLLM(), entrada)
    await runtime.disparadores.guardar(Disparador('reel', (), 'ficha_programa', {'programa': MAESTRIA}, '456'))
    await runtime.store.guardar_eventos(normalizar_eventos(payload, runtime.cuentas['instagram']))
    assert await runtime.consumidor.paso() and await runtime.consumidor.paso()
    assert any(MAESTRIA in m.texto for _, m in cliente.enviados)


@pytest.mark.parametrize('tipo,texto', [('historia', 'info'), ('anuncio', '')])
async def test_dm_con_referencia_ejecuta_la_plantilla_configurada(construir_runtime, tipo, texto):
    archivo = 'instagram_respuesta_historia' if tipo == 'historia' else 'instagram_anuncio_click_to_direct'
    payload = cargar(archivo)
    entrada = payload['entry'][0]['messaging'][0]
    if tipo == 'historia':
        referencia = entrada['message']['reply_to']['story']['id']
        entrada['message']['text'] = texto
    else:
        anuncio = entrada.pop('message')['referral']
        referencia = anuncio['ref']
        entrada['postback'] = {'referral': anuncio, 'payload': 'GET_STARTED'}
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada)
    await runtime.disparadores.guardar(Disparador('eventos', (), 'eventos', {'consulta': 'Educación'}, referencia))
    await runtime.store.guardar_eventos(normalizar_eventos(payload, runtime.cuentas['instagram']))
    assert await runtime.consumidor.paso() and await runtime.consumidor.paso()
    assert [m.texto for _, m in cliente.enviados] == ['No hay eventos próximos publicados sobre «Educación».']
    assert not llm.llamadas


async def test_precio_de_publicacion_con_disparador_de_eventos_conserva_el_programa(construir_runtime):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = 'precios'
    adjunto = entrada['message']['attachments'][0]['payload']
    adjunto['title'] = MAESTRIA
    _, runtime, _ = construir_runtime(ScriptLLM(elegir('pedir_informacion')), entrada)
    await runtime.disparadores.guardar(Disparador('eventos', (), 'eventos', {}, adjunto['ig_post_media_id']))
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    sesion = await runtime.aplicacion.sesiones.load(evento.conversation_id)
    assert sesion.estado.informacion.programa.nombre == MAESTRIA


@pytest.mark.parametrize('tipo,campo', [
    (MensajeBotones, 'opciones'),
    (MensajeRespuestasRapidas, 'opciones'),
    (MensajeLista, 'elementos'),
])
def test_outbox_con_opciones_se_puede_decodificar_en_main(tipo, campo):
    @dataclass
    class OpcionMain:
        titulo: str
        valor: str = ''
        url: str = ''
        detalle: str = ''
        corto: str = ''

    opcion = Opcion('Eventos', 'eventos', detalle='Próximos', corto='Agenda',
                   plantilla='eventos', parametros={'consulta': 'Educación'})
    datos = json.loads(json.dumps(codificar(tipo('Elija una opción', (opcion,)))))
    assert datos['tipo'] == tipo.__name__
    # El decodificador de main llama al constructor con todas las claves persistidas.
    assert tuple(OpcionMain(**o) for o in datos[campo]) == (
        OpcionMain('Eventos', 'eventos', '', 'Próximos', 'Agenda'),
    )


@pytest.mark.parametrize('url', [
    'https://ejemplo.test/publicacion-externa',
    'https://www.instagram.com/p/Ajena99/?igsh=ficticio',
])
async def test_publicacion_externa_compartida_sin_texto_no_responde_ni_abre_consulta(construir_runtime, url):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['attachments'] = [{
        'type': 'share',
        'payload': {
            'url': url,
            'title': f'Nota externa sobre {MAESTRIA}',
        },
    }]
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert not await runtime.consumidor.paso()
    assert not cliente.enviados
    assert llm.cantidad == 0
    assert await runtime.store.estado(evento.key) == 'done'
    sesion = await runtime.aplicacion.sesiones.load(evento.conversation_id)
    assert sesion.estado.foco is None
    assert sesion.estado.informacion is None


async def test_publicacion_externa_con_shortcode_y_consulta_explicita_responde(construir_runtime):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = '¿Cómo me comunico con FLACSO?'
    entrada['message']['attachments'] = [{
        'type': 'share',
        'payload': {'url': 'https://www.instagram.com/p/Ajena99/?igsh=ficticio'},
    }]
    llm = ScriptLLM(elegir('contacto'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any(CORREO in m.texto for _, m in cliente.enviados if hasattr(m, 'texto'))


async def test_referencia_con_oferta_ambigua_por_tema_pide_aclaracion_sin_sustituir(construir_runtime):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['attachments'][0]['payload']['title'] = 'Especialización en Salud Mental'
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    textos = [m.texto for _, m in cliente.enviados if hasattr(m, 'texto')]
    assert vistas.TEXTO_REFERENCIA_ACLARAR in textos
    assert not any(SALUD in texto for texto in textos)
    assert any(m.opciones for _, m in cliente.enviados if hasattr(m, 'opciones'))
    assert llm.cantidad == 0
    sesion = await runtime.aplicacion.sesiones.load(evento.conversation_id)
    assert sesion.estado.foco is None


async def test_referencia_graph_con_titulo_contradictorio_no_abre_ni_enfoca_oferta_corta(construir_runtime):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    adjunto = entrada['message']['attachments'][0]['payload']
    del adjunto['title']
    publicaciones = [PublicacionMeta(adjunto['ig_post_media_id'], 'Maestría en Salud Mental', '', '', '')]
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada, publicaciones)
    corta = 'Salud Mental'
    larga = 'Diploma en Salud Mental Comunitaria'
    runtime.consumidor.programas._catalogo.extend([
        resumen(10, corta, 'diploma'),
        resumen(11, larga, 'diploma'),
    ])
    runtime.consumidor.programas._ofertas[10] = oferta(10, corta, 'diploma')
    runtime.consumidor.programas._ofertas[11] = oferta(11, larga, 'diploma')
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    textos = [m.texto for _, m in cliente.enviados if hasattr(m, 'texto')]
    assert vistas.TEXTO_REFERENCIA_ACLARAR in textos
    assert not any(corta in texto or larga in texto for texto in textos)
    assert any(m.opciones for _, m in cliente.enviados if hasattr(m, 'opciones'))
    assert llm.cantidad == 0
    sesion = await runtime.aplicacion.sesiones.load(evento.conversation_id)
    assert sesion.estado.foco is None


@pytest.mark.parametrize('texto', [
    '👏',
    '¡Muchas gracias!',
    'Gracias por la invitación',
    'Gracias por la información',
    'Qué lindo el programa',
    'Qué lindo el programa!',
    'No quiero saber el precio',
])
async def test_mencion_en_historia_sin_pedido_academico_no_responde_ni_abre_consulta(construir_runtime, texto):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = texto
    entrada['message']['attachments'] = [
        {'type': 'story_mention', 'payload': {'url': 'https://cdn.example.test/recurso'}},
    ]
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    assert evento.referencia_tipo == 'mencion_historia'
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert not await runtime.consumidor.paso()
    assert not cliente.enviados
    assert llm.cantidad == 0
    assert await runtime.store.estado(evento.key) == 'done'
    sesion = await runtime.aplicacion.sesiones.load(evento.conversation_id)
    assert sesion.estado.foco is None
    assert sesion.estado.informacion is None


@pytest.mark.parametrize('texto', [
    '¿Cómo me comunico con FLACSO?',
    'Quiero saber el horario',
    'Tienen fechas de inicio',
    'Me pasan el plan de estudios',
    'Hay cupos disponibles',
    'Gracias. ¿Cuándo empiezan?',
])
async def test_mencion_en_historia_con_pregunta_explicita_responde(construir_runtime, texto):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = texto
    entrada['message']['attachments'] = [
        {'type': 'story_mention', 'payload': {'url': 'https://cdn.example.test/recurso'}},
    ]
    llm = ScriptLLM(elegir('contacto'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    assert evento.referencia_tipo == 'mencion_historia'
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any(CORREO in m.texto for _, m in cliente.enviados if hasattr(m, 'texto'))
    assert llm.cantidad == 1
    [(_, _, turns)] = llm.llamadas
    assert turns[-2].text == '(mencionó a FLACSO en una historia)'
    assert turns[-1].text.startswith(texto)


async def test_mencion_en_historia_con_disparador_no_responde_sin_solicitud(construir_runtime):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = 'Gracias por la información'
    entrada['message']['attachments'] = [{
        'type': 'story_mention',
        'payload': {'id': '18000000000000001', 'url': 'https://cdn.example.test/recurso'},
    }]
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada)
    await runtime.disparadores.guardar(
        Disparador('historia-global', ('información',), 'ficha_programa', {'programa': SALUD}),
    )
    await runtime.disparadores.guardar(
        Disparador('historia-id', (), 'ficha_programa', {'programa': SALUD}, '18000000000000001'),
    )
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    assert evento.referencia_tipo == 'mencion_historia'
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert not await runtime.consumidor.paso()
    assert not cliente.enviados
    assert llm.cantidad == 0
    assert await runtime.store.estado(evento.key) == 'done'
    sesion = await runtime.aplicacion.sesiones.load(evento.conversation_id)
    assert sesion.estado.foco is None
    assert sesion.estado.informacion is None


@pytest.mark.parametrize('texto', [
    '👏',
    'Gracias por compartir',
])
async def test_publicacion_externa_con_reaccion_o_agradecimiento_no_responde_ni_abre_consulta(construir_runtime, texto):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = texto
    entrada['message']['attachments'] = [{
        'type': 'share',
        'payload': {
            'url': 'https://ejemplo.test/publicacion-externa',
            'title': f'Nota externa sobre {MAESTRIA}',
        },
    }]
    llm = ScriptLLM(elegir('contacto'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert not await runtime.consumidor.paso()
    assert not cliente.enviados
    assert llm.cantidad == 0
    assert await runtime.store.estado(evento.key) == 'done'
    sesion = await runtime.aplicacion.sesiones.load(evento.conversation_id)
    assert sesion.estado.foco is None
    assert sesion.estado.informacion is None


@pytest.mark.parametrize('tipo_entrada,payload_accion', [
    ('postback', 'contacto'),
    ('quick_reply', 'contacto'),
])
async def test_publicacion_externa_con_interaccion_estructurada_o_confirmacion_responde(
    construir_runtime, tipo_entrada, payload_accion,
):
    payload = cargar('instagram_publicacion_compartida')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['attachments'] = [{
        'type': 'share',
        'payload': {
            'url': 'https://ejemplo.test/publicacion-externa',
            'title': f'Nota externa sobre {MAESTRIA}',
        },
    }]
    if tipo_entrada == 'postback':
        entrada.get('message', {}).pop('text', None)
        entrada['postback'] = {
            'mid': 'mid.postback.123',
            'title': 'Contacto',
            'payload': payload_accion,
        }
    else:
        entrada['message']['text'] = 'Contacto'
        entrada['message']['quick_reply'] = {'payload': payload_accion}

    llm = ScriptLLM(elegir('contacto'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    assert evento.tipo_entrada == tipo_entrada
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    assert any(CORREO in m.texto for _, m in cliente.enviados if hasattr(m, 'texto'))
    assert llm.cantidad == 1


async def test_respuesta_a_historia_propia_vacia_sin_disparador_aclara(construir_runtime):
    payload = cargar('instagram_respuesta_historia')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message']['text'] = ''
    llm = ScriptLLM()
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    assert evento.referencia_tipo == 'historia'
    await runtime.store.guardar_eventos([evento])
    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()
    textos = [m.texto for _, m in cliente.enviados if hasattr(m, 'texto')]
    assert vistas.TEXTO_REFERENCIA_ACLARAR in textos
    assert any(m.opciones for _, m in cliente.enviados if hasattr(m, 'opciones'))
    assert llm.cantidad == 0
    sesion = await runtime.aplicacion.sesiones.load(evento.conversation_id)
    assert sesion.estado.foco is None


async def test_secuencia_respuestas_automaticas_distintas_no_genera_bucle_y_reanuda_con_humano(construir_runtime):
    payload_base = cargar('instagram_respuesta_historia')
    entrada_base = payload_base['entry'][0]['messaging'][0]

    # Guion del LLM: solo debe invocarse cuando finalmente llega la consulta humana genuina
    llm = ScriptLLM(elegir('contacto'))
    _, runtime, cliente = construir_runtime(llm, entrada_base)

    # Secuencia de mensajes automáticos entrantes con contenido distinto y sin mención/adjunto
    mensajes_auto = [
        ('mid-auto-1', '¡Hola! Gracias por escribirnos. En este momento no estamos disponibles.', 1000),
        ('mid-auto-2', 'Nuestro horario de atención es de lunes a viernes de 9 a 18 hs.', 2000),
        ('mid-auto-3', 'Dejanos tu mensaje y te responderemos a la brevedad.', 3000),
    ]

    eventos_auto = []
    for mid, texto, ts_offset in mensajes_auto:
        payload = cargar('instagram_respuesta_historia')
        # Limpiar referencia a historia para que ingrese como mensaje directo de texto ordinario
        payload['entry'][0]['messaging'][0]['message'].pop('reply_to', None)
        payload['entry'][0]['messaging'][0]['message']['mid'] = mid
        payload['entry'][0]['messaging'][0]['message']['text'] = texto
        payload['entry'][0]['messaging'][0]['timestamp'] = entrada_base['timestamp'] + ts_offset
        [ev] = normalizar_eventos(payload, runtime.cuentas['instagram'])
        eventos_auto.append(ev)

    await runtime.store.guardar_eventos(eventos_auto)

    # Procesar la secuencia de respuestas automáticas: no deben generar respuestas salientes
    for ev in eventos_auto:
        assert await runtime.consumidor.paso()
        assert await runtime.store.estado(ev.key) == 'done'

    assert len(cliente.enviados) == 0, 'Las respuestas automáticas entrantes no deben generar mensajes salientes'
    assert llm.cantidad == 0, 'El LLM no debe ser invocado ante mensajes automáticos de bot'

    # Consulta humana posterior que comprueba reanudación normal del servicio
    payload_humano = cargar('instagram_respuesta_historia')
    payload_humano['entry'][0]['messaging'][0]['message'].pop('reply_to', None)
    payload_humano['entry'][0]['messaging'][0]['message']['mid'] = 'mid-humano-4'
    payload_humano['entry'][0]['messaging'][0]['message']['text'] = 'Hola, quisiera saber los medios de contacto institucional'
    payload_humano['entry'][0]['messaging'][0]['timestamp'] = entrada_base['timestamp'] + 4000
    [ev_humano] = normalizar_eventos(payload_humano, runtime.cuentas['instagram'])

    await runtime.store.guardar_eventos([ev_humano])
    assert await runtime.consumidor.paso()  # preparación
    assert await runtime.consumidor.paso()  # entrega

    assert llm.cantidad == 1
    assert any(CORREO in m.texto for _, m in cliente.enviados if hasattr(m, 'texto'))


async def test_consulta_humana_sobre_horario_no_se_suprime_como_respuesta_automatica(construir_runtime):
    payload = cargar('instagram_respuesta_historia')
    entrada = payload['entry'][0]['messaging'][0]
    entrada['message'].pop('reply_to', None)
    entrada['message']['mid'] = 'mid-horario-humano'
    entrada['message']['text'] = 'Hola, quisiera saber el horario de atención'

    llm = ScriptLLM(elegir('contacto'))
    _, runtime, cliente = construir_runtime(llm, entrada)
    [evento] = normalizar_eventos(payload, runtime.cuentas['instagram'])
    await runtime.store.guardar_eventos([evento])

    assert await runtime.consumidor.paso()
    assert await runtime.consumidor.paso()

    assert llm.cantidad == 1
    assert any(CORREO in m.texto for _, m in cliente.enviados if hasattr(m, 'texto'))
