"""Comentarios en la Página de Facebook (también en anuncios): webhook «feed», cliente Graph, moderación y la pregunta concreta."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from asistente.application.comentarios import AtenderComentario, Comentario
from asistente.application.respuestas import vistas
from asistente.domain.comentarios import es_pregunta
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.comentarios import ComentarioMeta, ComentarioStore, normalizar_comentarios
from asistente.infrastructure.meta.models import MetaCuenta
from asistente.interfaces.meta.moderacion import DecisionesModeracion
from asistente.interfaces.meta.publicaciones import es_media_id
from dobles_comentarios import POR_DEFECTO, GENERO, RepoFijo
from dobles_moderacion import Instagram, TelegramFalso
from helpers import RepoProgramas, ScriptLLM, armar, elegir, oferta, resumen

PAGINA = MetaCuenta("messenger", "100200", "tok", "sec", "ver", "v26.0")
POST = "100200_555"
FOCO = Foco(Categoria.OFERTA, 7, "Diplomado DEPPI")


def _feed(**valor):
    base = {"item": "comment", "verb": "add", "comment_id": "100200_555_c1", "post_id": POST, "parent_id": POST,
            "message": "¿Podemos participar de otro país?", "from": {"id": "u9", "name": "Ana"},
            "created_time": 1_700_000_000}
    return {"object": "page", "entry": [{"id": "100200", "time": 1, "changes": [{"field": "feed", "value": {**base, **valor}}]}]}


# --- Webhook -----------------------------------------------------------------------------------------


def test_un_comentario_nuevo_en_la_pagina_se_normaliza():
    [c] = normalizar_comentarios(_feed(message="Hola paulacurras28@gmail.com"), PAGINA)
    assert (c.comentario_id, c.channel, c.account_id, c.user_id, c.publicacion_id) == ("100200_555_c1", "messenger", "100200", "u9", POST)
    assert "paulacurras28" not in c.texto and c.occurred_at == datetime.fromtimestamp(1_700_000_000, tz=UTC)
    assert c.conversation_id == "messenger:100200:u9"


def test_un_comentario_sin_parent_id_tambien_vale():
    assert len(normalizar_comentarios(_feed(parent_id=None), PAGINA)) == 1


@pytest.mark.parametrize("valor", [
    {"from": {"id": "100200"}},                 # la propia Página (incluida nuestra respuesta pública)
    {"parent_id": "100200_555_c0"},             # respuesta dentro de un hilo
    {"item": "post"}, {"item": "reaction"},  # no es un comentario
    {"verb": "edited"}, {"verb": "remove"}, {"verb": "hide"},
    {"message": "  "}, {"message": None}, {"post_id": ""}, {"comment_id": ""}, {"from": {}},
])
def test_lo_que_no_es_un_comentario_nuevo_de_otra_persona_se_ignora(valor):
    assert normalizar_comentarios(_feed(**valor), PAGINA) == []


def test_sin_fecha_valida_usa_la_hora_actual_y_otros_campos_o_cuentas_se_ignoran():
    [c] = normalizar_comentarios(_feed(created_time="x"), PAGINA)
    assert datetime.now(UTC) - c.occurred_at < timedelta(minutes=1)
    otro_campo = _feed()
    otro_campo["entry"][0]["changes"][0]["field"] = "mention"
    ajena = _feed()
    ajena["entry"][0]["id"] = "otra"
    instagram = {**_feed(), "object": "instagram"}
    assert [normalizar_comentarios(p, PAGINA) for p in (otro_campo, ajena, instagram)] == [[], [], []]


# --- Cliente Graph -----------------------------------------------------------------------------------


def _cliente(manejador, cuenta=PAGINA) -> MetaClient:
    return MetaClient(cuenta, httpx.AsyncClient(transport=httpx.MockTransport(manejador)))


async def test_responder_publico_en_facebook_usa_comments():
    vistos = []

    def manejador(request):
        vistos.append(request)
        return httpx.Response(200, json={"id": "r1"})

    r = await _cliente(manejador).responder_publico("100200_555_c1", "gracias")
    assert r.estado == "enviada" and vistos[0].url.host == "graph.facebook.com"
    assert vistos[0].url.path == "/v26.0/100200_555_c1/comments" and b'"message":"gracias"' in vistos[0].content.replace(b" ", b"")


@pytest.mark.parametrize(("ocultar", "esperado"), [(True, "true"), (False, "false")])
async def test_ocultar_y_mostrar_en_facebook_usa_is_hidden(ocultar, esperado):
    vistos = []

    def manejador(request):
        vistos.append(request)
        return httpx.Response(200, json={"success": True})

    r = await _cliente(manejador).ocultar_comentario("100200_555_c1", ocultar)
    assert r.estado == "enviada" and vistos[0].url.path == "/v26.0/100200_555_c1"
    assert vistos[0].url.params["is_hidden"] == esperado and "hide" not in vistos[0].url.params


async def test_detalle_de_un_comentario_de_facebook_trae_el_nombre_y_el_enlace_de_la_publicacion():
    def manejador(request):
        if request.url.path.endswith("_c1"):
            assert request.url.params["fields"] == "from{name}"
            return httpx.Response(200, json={"from": {"name": "Ana Pérez", "id": "u9"}})
        assert request.url.params["fields"] == "permalink_url"
        return httpx.Response(200, json={"permalink_url": "https://www.facebook.com/100200/posts/555"})

    assert await _cliente(manejador).detalle_comentario("100200_555_c1", POST) == (
        "Ana Pérez", "https://www.facebook.com/100200/posts/555")


async def test_detalle_de_facebook_con_respuesta_sin_nombre_devuelve_vacios():
    assert await _cliente(lambda r: httpx.Response(200, json={"from": None})).detalle_comentario("c", "p") == ("", "")


async def test_obtener_publicacion_de_facebook_lee_el_texto_y_el_enlace():
    vistos = []

    def manejador(request):
        vistos.append(request)
        return httpx.Response(200, json={"message": "Diplomado DEPPI", "permalink_url": "https://www.facebook.com/100200/posts/555"})

    p = await _cliente(manejador).obtener_publicacion(POST)
    assert (p.id, p.titulo, p.permalink) == (POST, "Diplomado DEPPI", "https://www.facebook.com/100200/posts/555")
    assert vistos[0].url.params["fields"] == "message,permalink_url"


def test_los_ids_de_publicacion_de_facebook_valen_para_las_etiquetas():
    assert es_media_id(POST) and es_media_id("17900000000000001")
    assert not es_media_id("_555") and not es_media_id("1_2_3") and not es_media_id("1" * 20 + "_" + "2" * 20)


# --- Moderación: el cliente de la red del comentario ------------------------------------------------------


async def test_la_decision_de_moderar_usa_el_cliente_del_canal_del_comentario(tmp_path):
    from asistente.infrastructure.meta.moderacion import ModeracionStore

    url = f"sqlite+aiosqlite:///{tmp_path / 'f.db'}"
    comentarios, avisos = ComentarioStore(url), ModeracionStore(url)
    await comentarios.guardar([
        ComentarioMeta("100200_555_c1", "messenger", "100200", "u9", POST, "x", datetime.now(UTC)),
        ComentarioMeta("c2", "instagram", "ig1", "u1", "P1", "x", datetime.now(UTC)),
    ])
    assert [await comentarios.canal("100200_555_c1"), await comentarios.canal("c2"), await comentarios.canal("no")] == [
        "messenger", "instagram", None]
    instagram, facebook = Instagram(), Instagram()
    for cid in ("100200_555_c1", "c2"):
        await avisos.crear(cid, "P", "x", "insulto", "", "aviso", "")
    decisiones = DecisionesModeracion(avisos, comentarios, instagram, TelegramFalso(), facebook=facebook)
    assert (await decisiones.aplicar("100200_555_c1", "ocultar", "t:1")).ok
    assert (await decisiones.aplicar("c2", "eliminar", "t:1")).ok
    assert (await decisiones.aplicar("100200_555_c1", "mostrar", "t:1")).ok
    assert facebook.acciones == [("ocultar", "100200_555_c1"), ("mostrar", "100200_555_c1")]
    assert instagram.acciones == [("eliminar", "c2")]
    await comentarios.close()
    await avisos.close()


async def test_un_error_de_facebook_se_informa_como_facebook(tmp_path):
    from asistente.infrastructure.meta.moderacion import ModeracionStore

    url = f"sqlite+aiosqlite:///{tmp_path / 'f.db'}"
    comentarios, avisos = ComentarioStore(url), ModeracionStore(url)
    await comentarios.guardar([ComentarioMeta("100200_555_c1", "messenger", "100200", "u9", POST, "x", datetime.now(UTC))])
    await avisos.crear("100200_555_c1", POST, "x", "insulto", "", "aviso", "")
    decisiones = DecisionesModeracion(avisos, comentarios, Instagram(), None, facebook=Instagram("rechazada"))
    r = await decisiones.aplicar("100200_555_c1", "ocultar", "t:1")
    assert not r.ok and r.mensaje.startswith("Facebook no lo pudo ocultar")
    await comentarios.close()
    await avisos.close()


# --- Responder la pregunta ---------------------------------------------------------------------------


@pytest.mark.parametrize(("texto", "es"), [
    ("¿Podemos participar de otro país?", True), ("Se puede cursar desde Chile", True),
    ("Cuándo empieza", True), ("hay cupos?", True),
    ("¡Felicitaciones!", False), ("Qué lindo", False), ("Me encantó", False), ("", False),
])
def test_una_pregunta_lleva_signo_o_abre_con_una_interrogativa(texto, es):
    assert es_pregunta(texto) is es


def _programas():
    return RepoProgramas(
        [resumen(7, "Diplomado DEPPI", "diploma")],
        ofertas=[oferta(7, "Diplomado DEPPI", "diploma", True)],
    )


def _atender(llm, *, vinculados=("Diplomado DEPPI",), foco=FOCO, disparadores=()):
    from asistente.application.comentarios import Vinculos

    agente, _, _ = armar(llm, programas=_programas())
    pedidos = []

    async def etiquetas(_):
        return Vinculos(tuple(vinculados))

    async def de_foco(nombre):
        pedidos.append(nombre)
        return foco

    return AtenderComentario(agente, RepoFijo(*disparadores), None, etiquetas, foco=de_foco), agente, pedidos


async def test_una_pregunta_sobre_un_anuncio_de_un_programa_se_contesta_con_ese_programa_en_foco():
    atender, _, pedidos = _atender(ScriptLLM(elegir("ficha_programa", aspecto="modalidad")))
    atencion = await atender.ejecutar(Comentario("c", POST, "messenger:100200:u9", "u9", "¿Podemos participar de otro país?"))
    assert pedidos == ["Diplomado DEPPI"]
    assert atencion.privado.texto.startswith(vistas.TEXTO_COMENTARIO_APERTURA)
    assert "Modalidad: Virtual" in atencion.privado.texto and atencion.publico == vistas.TEXTO_COMENTARIO_PUBLICO


async def test_el_turno_de_la_pregunta_queda_en_la_sesion_con_el_programa_en_foco():
    atender, agente, _ = _atender(ScriptLLM(elegir("ficha_programa", aspecto="modalidad")))
    await atender.ejecutar(Comentario("c", POST, "messenger:100200:u9", "u9", "¿Podemos participar de otro país?"))
    sesion = await agente._store.load("messenger:100200:u9")
    assert (sesion.estado.foco.categoria, sesion.estado.foco.id) == (FOCO.categoria, FOCO.id)


@pytest.mark.parametrize("texto", ["info", "me interesa"])
async def test_un_pedido_generico_sigue_abriendo_la_ficha_sin_llamar_a_la_ia(texto):
    atender, _, pedidos = _atender(ScriptLLM())  # sin guion: una llamada a la IA fallaría
    atencion = await atender.ejecutar(Comentario("c", POST, "messenger:100200:u9", "u9", texto))
    assert atencion.privado.texto.startswith(vistas.TEXTO_COMENTARIO_APERTURA) and pedidos == []


async def test_una_felicitacion_en_la_publicacion_no_abre_nada():
    atender, _, pedidos = _atender(ScriptLLM())
    assert await atender.ejecutar(Comentario("c", POST, "m:100200:u9", "u9", "¡Felicitaciones, excelente propuesta!")) is None
    assert pedidos == []


async def test_una_pregunta_en_una_publicacion_con_varios_programas_o_sin_programa_no_se_contesta():
    atender, _, _ = _atender(ScriptLLM(), vinculados=("Diplomado DEPPI", "Maestría en Género"))
    assert await atender.ejecutar(Comentario("c", POST, "m:100200:u9", "u9", "¿Podemos participar de otro país?")) is None
    atender, _, _ = _atender(ScriptLLM(), vinculados=())
    assert await atender.ejecutar(Comentario("c", POST, "m:100200:u9", "u9", "¿Podemos participar de otro país?")) is None


async def test_si_el_programa_no_tiene_foco_se_abre_la_ficha_general():
    atender, _, _ = _atender(ScriptLLM(), foco=None)
    atencion = await atender.ejecutar(Comentario("c", POST, "m:100200:u9", "u9", "¿Podemos participar de otro país?"))
    assert atencion.privado.texto.startswith(vistas.TEXTO_COMENTARIO_APERTURA) and "Diplomado DEPPI" in atencion.privado.texto


async def test_si_falla_el_foco_se_abre_la_ficha_general():
    agente, _, _ = armar(ScriptLLM(), programas=_programas())

    async def roto(nombre):
        raise RuntimeError("sin sitio")

    atender = AtenderComentario(agente, RepoFijo(POR_DEFECTO), foco=roto)
    atencion = await atender.ejecutar(Comentario("c", "P1", "m:100200:u9", "u9", "cuánto sale"))
    assert atencion.privado.texto.startswith(vistas.TEXTO_COMENTARIO_APERTURA)


async def test_una_palabra_clave_configurada_conserva_su_respuesta_fija():
    atender, _, pedidos = _atender(ScriptLLM(), disparadores=(GENERO,))
    atencion = await atender.ejecutar(Comentario("c", POST, "m:100200:u9", "u9", "¿Tienen género?"))
    assert atencion.privado.texto.startswith(vistas.TEXTO_COMENTARIO_APERTURA) and pedidos == []

