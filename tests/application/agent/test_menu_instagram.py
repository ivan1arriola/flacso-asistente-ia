"""Del privado numerado de un comentario a la selección de tipo por DM, sin red."""

from contextlib import AsyncExitStack
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from helpers import ScriptLLM, armar, elegir
from dobles_comentarios import ClienteFalso, RepoFijo

from asistente.application.comentarios import AtenderComentario
from asistente.application.respuestas import vistas
from asistente.application.retencion import PoliticaRetencion
from asistente.infrastructure.meta.comentarios import ComentarioMeta, ComentarioStore
from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.infrastructure.meta.models import MetaCuenta, ResultadoEnvio
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.infrastructure.wordpress.api import WordPressApi
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository
from asistente.interfaces.meta.comentarios import ConsumidorComentarios
from asistente.interfaces.meta.worker import ConsumidorMeta
from asistente.interfaces.presentacion import MensajeLista, MensajeRespuestasRapidas

_CATALOGO = "/wp-json/flacso/v1/chatbot/catalogo"


class TransporteFicticio:
    def __init__(self, *estados):
        self.estados = list(estados)
        self.enviados = []

    async def enviar(self, usuario, mensaje):
        self.enviados.append((usuario, mensaje))
        estado = self.estados.pop(0) if self.estados else "enviada"
        return ResultadoEnvio(estado, "id-ficticio" if estado == "enviada" else "")

    async def close(self):
        pass


@pytest.fixture
async def instagram(tmp_path):
    ahora = datetime(2026, 11, 1, 12, tzinfo=UTC)
    solicitudes = []
    estado_http = 200
    reloj_cache = 0

    def wordpress(request):
        solicitudes.append((request.method, request.url.path, request.url.query))
        return httpx.Response(estado_http, json={"items": [
            {"id": 1, "kind": "offer", "title": "Maestría en Género", "type": "maestria", "abreviacion": "MG"},
            {"id": 2, "kind": "offer", "title": "Diplomado en Salud", "type": "diplomado", "abreviacion": "DS"},
            {"id": 3, "kind": "offer", "title": "Diploma en Infancias", "type": "diploma", "abreviacion": "DI"},
            {"id": 4, "kind": "offer", "title": "Especialización en Educación", "type": "especializacion",
             "abreviacion": "EE"},
        ]})

    async with AsyncExitStack() as recursos:
        http = await recursos.enter_async_context(httpx.AsyncClient(
            base_url="https://flacso.edu.uy", transport=httpx.MockTransport(wordpress),
        ))
        api = WordPressApi("https://flacso.edu.uy", http=http, reloj=lambda: reloj_cache)
        url = f"sqlite+aiosqlite:///{tmp_path / 'meta.db'}"
        sesiones = SqlSessionStore(url, PoliticaRetencion(expiracion_habilitada=True), ahora=lambda: ahora)
        comentarios = ComentarioStore(url)
        inbox = MetaEventStore(url)
        for store in (sesiones, comentarios, inbox):
            recursos.push_async_callback(store.close)

        async def preparar(llm, *, vencido=True, wordpress_caido=False, con_cache=False):
            nonlocal ahora, estado_http, reloj_cache

            agente, _, _ = armar(llm, WordPressProgramasRepository(api), store=sesiones)
            privado = ClienteFalso()
            consumidor = ConsumidorComentarios(
                AtenderComentario(agente, RepoFijo()), comentarios, {"instagram": privado},
                sesiones=sesiones, enviar=True, ahora=lambda: ahora,
            )
            comentario = ComentarioMeta("c1", "instagram", "ig1", "u1", "p1", "info", ahora)
            await comentarios.guardar([comentario])
            assert await consumidor.paso() and await consumidor.paso()
            texto = privado.enviados[0][2]
            assert "1. Ver posgrados\n2. Qué abre pronto\n3. Eventos\n4. Pedir información" in texto
            assert texto.endswith("Responda con el número de la opción.")
            assert (await sesiones.load(comentario.conversation_id)).opciones == vistas.MENU_INICIAL

            if con_cache:
                await api.get_json(_CATALOGO)
                reloj_cache += 600
            if vencido:
                ahora += timedelta(minutes=61)
                assert (await sesiones.load(comentario.conversation_id)).opciones == ()
            estado_http = 503 if wordpress_caido else 200

            dm = TransporteFicticio()
            worker = ConsumidorMeta(agente, inbox, {"instagram": dm}, sesiones=sesiones,
                                     enviar=True, ahora=lambda: ahora)
            cuenta = MetaCuenta("instagram", "ig1", "token", "secreto", "verify", "v26.0")

            async def responder(texto, *, payload=None):
                mensaje = {"mid": f"m{len(dm.enviados)}", "text": texto}
                if payload is not None:
                    mensaje["quick_reply"] = {"payload": payload}
                evento = {"sender": {"id": "u1"}, "recipient": {"id": "ig1"}, "message": mensaje,
                          "timestamp": int(ahora.timestamp() * 1000)}
                anteriores = len(dm.enviados)
                eventos = normalizar_eventos({"object": "instagram", "entry": [
                    {"id": "ig1", "messaging": [evento]},
                ]}, cuenta)
                assert await inbox.guardar_eventos(eventos) == 1
                assert await worker.paso() and await worker.paso()
                return [mensaje for _, mensaje in dm.enviados[anteriores:]]

            return responder, solicitudes

        yield preparar


@pytest.mark.parametrize("con_cache", [False, True])
async def test_caso_a_numero_sin_opciones_y_ver_posgrados_con_wordpress_caido(instagram, con_cache):
    llm = ScriptLLM(elegir("fuera_de_alcance"), elegir("buscar_programas", consulta="posgrados"))
    responder, solicitudes = await instagram(llm, wordpress_caido=True, con_cache=con_cache)
    menu, = await responder("1")
    tipos_o_error, = await responder("Ver posgrados")
    assert tipos_o_error.texto == (
        "¿Qué tipo de propuesta le interesa?" if con_cache else vistas.TEXTO_SIN_FUENTE
    )
    assert isinstance(menu, MensajeRespuestasRapidas)
    assert [o.titulo for o in menu.opciones] == [o.titulo for o in vistas.MENU_INICIAL]
    assert menu.texto == "Elija una opción del menú para continuar."
    assert solicitudes == [("GET", _CATALOGO, b"")] * (2 if con_cache else 1)
    assert llm.cantidad == 0


@pytest.mark.parametrize("vencido", [True, False])
async def test_caso_b_del_menu_numerado_al_boton_diplomados(instagram, vencido):
    llm = ScriptLLM() if vencido else ScriptLLM(elegir("buscar_programas"))
    responder, _ = await instagram(llm, vencido=vencido)
    primero, = await responder("1")
    tipos, = await responder("Ver posgrados")
    assert isinstance(tipos, MensajeRespuestasRapidas)
    assert tipos.texto == "¿Qué tipo de propuesta le interesa?"
    diplomados = next(o for o in tipos.opciones if o.titulo == "Diplomados")
    respuesta = await responder("Diplomados", payload=diplomados.valor)
    lista = next(m for m in respuesta if isinstance(m, MensajeLista))
    assert [o.titulo for o in lista.elementos] == ["Diplomado en Salud"]
    assert primero.texto == ("Elija una opción del menú para continuar." if vencido else tipos.texto)
    assert llm.cantidad == (0 if vencido else 1)
