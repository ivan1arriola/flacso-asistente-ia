"""Cómo las respuestas usan lo vinculado a una publicación: ficha, opciones, eventos con enlace, mixto y prioridades."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from asistente import meta_container
from asistente.application.comentarios import (
    AtenderComentario, Comentario, Vinculos, decision_de_vinculos, resolver_publicacion,
)
from asistente.application.messages import IncomingMessage
from asistente.application.respuestas import vistas
from asistente.config import Settings
from asistente.domain.comentarios import Disparador
from asistente.domain.eventos import Evento
from asistente.infrastructure.meta.comentarios import DisparadorStore
from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.infrastructure.meta.models import MetaCuenta
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.infrastructure.telegram.client import TelegramClient
from asistente.interfaces.meta.worker import ConsumidorMeta
from dobles_comentarios import RepoFijo
from dobles_publicaciones import InstagramFalso, TelegramFalso, armar_servicio, cerrar
from helpers import CORREO, RepoEventos, RepoProgramas, ScriptLLM, armar, oferta, resumen
from dobles_meta import TransporteFicticio

MAESTRIA = "Maestría en Educación, Sociedad y Política"
SALUD = "Diploma en Salud Mental, Subjetividad y Trabajo"
CHARLA = "Investigar para comprender la desigualdad"
POR_DEFECTO = Disparador("post-1", (), "ficha_programa", {"programa": SALUD}, publicacion="P1")
MEDIA_ID = "18100000000000001"


def _charla(id=50, titulo=CHARLA, url="https://flacso.edu.uy/e/50/", inscripcion="https://flacso.edu.uy/e/50/insc"):
    return Evento(id, titulo, datetime(2026, 11, 5, 18, 0), "virtual", 90, "", "", "", url,
                  inscripcion_url=inscripcion, inscripcion_abierta=bool(inscripcion))


async def _vinculos(v):
    return v


# --- Decisión (application) --------------------------------------------------------------------------


def test_decision_de_vinculos_con_un_programa_abre_su_ficha():
    d = decision_de_vinculos(Vinculos((MAESTRIA,)))
    assert (d.disparador.respuesta, d.disparador.parametros) == ("ficha_programa", {"programa": MAESTRIA})


def test_decision_de_vinculos_con_varios_programas_ofrece_las_opciones():
    d = decision_de_vinculos(Vinculos((MAESTRIA, SALUD)))
    assert (d.disparador.respuesta, d.disparador.parametros) == ("elegir_programa", {"programas": [MAESTRIA, SALUD]})


def test_decision_de_vinculos_con_eventos_muestra_los_eventos_y_los_programas():
    d = decision_de_vinculos(Vinculos((MAESTRIA,), (50, 51)))
    assert d.disparador.respuesta == "vinculos_publicacion"
    assert d.disparador.parametros == {"programas": [MAESTRIA], "eventos": [50, 51]}


def test_decision_de_vinculos_sin_nada_no_decide():
    assert decision_de_vinculos(Vinculos()) is None


async def test_un_disparador_explicito_gana_sobre_las_etiquetas():
    d = await resolver_publicacion("info", "P1", [POR_DEFECTO], None, por_etiquetas=lambda: _vinculos(Vinculos((MAESTRIA,))))
    assert d.disparador is POR_DEFECTO


async def test_las_etiquetas_ganan_sobre_el_epigrafe_y_la_ia():
    async def por_titulo():
        return [SALUD]

    d = await resolver_publicacion("info", "P9", [], None, por_titulo=por_titulo,
                                   por_etiquetas=lambda: _vinculos(Vinculos((MAESTRIA,))))
    assert d.disparador.parametros == {"programa": MAESTRIA}


async def test_sin_etiquetas_se_usa_el_epigrafe_como_hoy():
    async def por_titulo():
        return [SALUD]

    d = await resolver_publicacion("info", "P9", [], None, por_titulo=por_titulo,
                                   por_etiquetas=lambda: _vinculos(Vinculos()))
    assert d.disparador.parametros == {"programa": SALUD}


async def test_si_las_etiquetas_fallan_se_sigue_con_el_epigrafe():
    async def rota():
        raise RuntimeError("sitio caído")

    async def por_titulo():
        return [SALUD]

    d = await resolver_publicacion("info", "P9", [], None, por_titulo=por_titulo, por_etiquetas=rota)
    assert d.disparador.parametros == {"programa": SALUD}


# --- Plantilla (texto y botones con datos reales) ----------------------------------------------------


def _agente(eventos):
    programas = RepoProgramas([resumen(1, MAESTRIA, "maestria"), resumen(2, SALUD, "diploma")],
                              [oferta(1, MAESTRIA), oferta(2, SALUD, "diploma")])
    return armar(ScriptLLM(), programas, eventos=RepoEventos(eventos))[0]


def _mensaje():
    return IncomingMessage("ig:1", "u1", "(comentario)")


async def test_vinculos_solo_con_un_evento_muestra_el_texto_y_el_boton_inscribirme():
    r = await _agente([_charla()]).abrir(_mensaje(), "vinculos_publicacion", {"eventos": [50]})
    assert r.texto.startswith("Próximos eventos:") and CHARLA in r.texto
    [opcion] = r.opciones
    assert (opcion.titulo, opcion.url, opcion.corto) == (CHARLA, "https://flacso.edu.uy/e/50/insc", "Inscribirme")


async def test_vinculos_con_un_evento_sin_inscripcion_ofrece_ver_el_evento_con_su_pagina():
    r = await _agente([_charla(inscripcion="")]).abrir(_mensaje(), "vinculos_publicacion", {"eventos": [50]})
    [opcion] = r.opciones
    assert opcion.url == "https://flacso.edu.uy/e/50/" and opcion.corto == ""


async def test_vinculos_con_varios_eventos_da_un_boton_de_enlace_por_evento():
    eventos = [_charla(50), _charla(51, "Segunda charla", "https://flacso.edu.uy/e/51/", "")]
    r = await _agente(eventos).abrir(_mensaje(), "vinculos_publicacion", {"eventos": [50, 51]})
    assert [o.url for o in r.opciones] == ["https://flacso.edu.uy/e/50/insc", "https://flacso.edu.uy/e/51/"]


async def test_vinculos_solo_muestra_los_eventos_vinculados():
    r = await _agente([_charla(50), _charla(51, "Otra charla")]).abrir(_mensaje(), "vinculos_publicacion", {"eventos": [51]})
    assert "Otra charla" in r.texto and CHARLA not in r.texto


async def test_vinculos_mixto_muestra_las_opciones_de_programa_y_los_enlaces_de_evento():
    r = await _agente([_charla()]).abrir(_mensaje(), "vinculos_publicacion", {"programas": [MAESTRIA], "eventos": [50]})
    assert r.texto.startswith(vistas.TEXTO_ELEGIR_PROGRAMA) and CHARLA in r.texto
    assert [o.plantilla for o in r.opciones] == ["ficha_programa", ""] and r.opciones[-1].url


async def test_vinculos_con_programas_y_sin_eventos_vigentes_ofrece_solo_los_programas():
    r = await _agente([]).abrir(_mensaje(), "vinculos_publicacion", {"programas": [MAESTRIA, SALUD], "eventos": [50]})
    assert r.texto == vistas.TEXTO_ELEGIR_PROGRAMA and len(r.opciones) == 2


async def test_vinculos_sin_programas_ni_eventos_vigentes_dice_que_no_hay_eventos():
    r = await _agente([]).abrir(_mensaje(), "vinculos_publicacion", {"eventos": [50]})
    assert r.texto == "No hay eventos próximos publicados." and r.opciones == ()


async def test_vinculos_guarda_en_el_historial_los_titulos_de_los_eventos():
    programas = RepoProgramas()
    store = SqlSessionStore("sqlite+aiosqlite:///:memory:")
    agente, almacen, _ = armar(ScriptLLM(), programas, eventos=RepoEventos([_charla()]))
    await agente.abrir(_mensaje(), "vinculos_publicacion", {"eventos": [50]})
    historial = (await almacen.load("ig:1")).history
    assert CHARLA in historial[-1].text
    await store.close()


# --- Comentarios -------------------------------------------------------------------------------------


async def test_un_comentario_generico_sobre_una_publicacion_etiquetada_abre_lo_vinculado():
    agente = _agente([_charla()])

    async def etiquetas(publicacion_id):
        assert publicacion_id == "P9"
        return Vinculos((), (50,))

    atencion = await AtenderComentario(agente, RepoFijo(), None, etiquetas).ejecutar(Comentario("c", "P9", "ig:1", "u", "info"))
    assert atencion.privado.texto.startswith(vistas.TEXTO_COMENTARIO_APERTURA) and CHARLA in atencion.privado.texto


async def test_un_comentario_sobre_una_publicacion_sin_etiquetas_pregunta_como_hoy():
    atencion = await AtenderComentario(_agente([]), RepoFijo(), None, lambda _: _vinculos(Vinculos())).ejecutar(
        Comentario("c", "P9", "ig:1", "u", "info"))
    assert vistas.TEXTO_COMENTARIO_ACLARAR in atencion.privado.texto


async def test_el_comentario_registra_la_publicacion_para_preguntar_y_usa_sus_etiquetas(tmp_path, monkeypatch):
    avisos = TelegramFalso()
    monkeypatch.setattr(TelegramClient, "enviar_con_botones", lambda self, texto, botones: avisos.enviar_con_botones(texto, botones))

    async def noop():
        pass

    monkeypatch.setattr(meta_container, "build_application", lambda _: SimpleNamespace(
        agent=None, start=noop, close=noop, store=None, api=None))
    settings = Settings(
        _env_file=None, database_url=f"sqlite+aiosqlite:///{tmp_path / 'c.db'}", gemini_api_key="k",
        meta_instagram_enabled=True, meta_graph_api_version="v26.0", meta_instagram_account_id="17841400000000000",
        meta_instagram_app_secret="s", meta_verify_token="v", meta_instagram_access_token="ig",
        meta_comentarios_enabled=True, meta_publicaciones_enabled=True, telegram_bot_token="123456:ABC",
        telegram_chat_id="-100", public_base_url="https://ia.flacso.edu.uy",
    )
    runtime = meta_container.build_meta_runtime(settings)
    try:
        etiquetas = runtime.consumidor_comentarios.atender._etiquetas
        assert await etiquetas("111") == Vinculos()
        await asyncio.gather(*runtime.publicaciones._tareas)
        assert len(avisos.mensajes) == 1 and (await runtime.publicaciones.store.obtener("111"))["estado"] == "preguntada"
        await runtime.publicaciones.store.guardar("111", {"programas": [], "seminarios": [], "eventos": [50]}, "ana")
        assert await etiquetas("111") == Vinculos((), (50,))
    finally:
        await runtime.close()


async def test_sin_publicaciones_activas_el_comentario_no_usa_etiquetas(tmp_path, monkeypatch):
    async def noop():
        pass

    monkeypatch.setattr(meta_container, "build_application", lambda _: SimpleNamespace(
        agent=None, start=noop, close=noop, store=None, api=None))
    settings = Settings(
        _env_file=None, database_url=f"sqlite+aiosqlite:///{tmp_path / 'c.db'}", gemini_api_key="k",
        meta_instagram_enabled=True, meta_graph_api_version="v26.0", meta_instagram_account_id="17841400000000000",
        meta_instagram_app_secret="s", meta_verify_token="v", meta_instagram_access_token="ig", meta_comentarios_enabled=True,
    )
    runtime = meta_container.build_meta_runtime(settings)
    try:
        assert runtime.consumidor_comentarios.atender._etiquetas is None and runtime.publicaciones is None
        assert runtime.despachador is None
    finally:
        await runtime.close()


# --- Mensajes directos -------------------------------------------------------------------------------


def _payload(tipo="ig_post", texto="info"):
    payload = json.loads((Path(__file__).parents[2] / "fixtures" / "meta" / "instagram_publicacion_compartida.json")
                         .read_text(encoding="utf-8"))
    mensaje = payload["entry"][0]["messaging"][0]["message"]
    mensaje["attachments"][0]["payload"]["title"] = "Convocatoria a la próxima cohorte"
    if texto is not None:
        mensaje["text"] = texto
    if tipo == "ig_reel":
        mensaje["attachments"] = [{"type": "ig_reel", "payload": {"reel_video_id": MEDIA_ID}}]
    return payload


@pytest.fixture
async def dm(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'dm.db'}"
    recursos = []

    async def armar_dm(payload, *, eventos=(), instagram=None):
        sesiones, store, disparadores = SqlSessionStore(url), MetaEventStore(url), DisparadorStore(url)
        programas = RepoProgramas([resumen(1, MAESTRIA, "maestria"), resumen(2, SALUD, "diploma")],
                                  [oferta(1, MAESTRIA), oferta(2, SALUD, "diploma")])
        llm = ScriptLLM()
        agente, _, _ = armar(llm, programas, correo=CORREO, store=sesiones, eventos=RepoEventos(list(eventos)))
        e = armar_servicio(tmp_path, instagram=instagram or InstagramFalso(), programas=programas,
                           eventos=RepoEventos(list(eventos)))
        transporte = TransporteFicticio()
        transporte.obtener_publicacion = e.instagram.obtener_publicacion
        consumidor = ConsumidorMeta(agente, store, {"instagram": transporte}, enviar=True, disparadores=disparadores,
                                    programas=programas, sesiones=sesiones, publicaciones=e.servicio)
        entrada = payload["entry"][0]["messaging"][0]
        consumidor.ahora = lambda: datetime.fromtimestamp(entrada["timestamp"] / 1000, UTC)
        cuenta = MetaCuenta("instagram", entrada["recipient"]["id"], "", "", "", "")
        await store.guardar_eventos(normalizar_eventos(payload, cuenta))
        recursos.extend([sesiones, store, disparadores])
        recursos.append(e)
        return SimpleNamespace(consumidor=consumidor, e=e, transporte=transporte, llm=llm, disparadores=disparadores)

    yield armar_dm
    for r in recursos:
        if hasattr(r, "servicio"):
            await cerrar(r)
        else:
            await r.close()


async def _correr(m):
    assert await m.consumidor.paso() and await m.consumidor.paso()
    return [mensaje for _, mensaje in m.transporte.enviados]


def _opciones(mensajes):
    return [o for m in mensajes for o in (getattr(m, "opciones", ()) or getattr(m, "elementos", ()))]


def _textos(mensajes):
    return [m.texto for m in mensajes]


async def _etiquetar(m, programas=(), seminarios=(), eventos=(), id=MEDIA_ID):
    await m.e.store.insertar(id, estado="sin_vinculo")
    await m.e.store.guardar(id, {"programas": list(programas), "seminarios": list(seminarios), "eventos": list(eventos)}, "ana")


async def test_un_dm_sobre_una_publicacion_con_un_programa_etiquetado_abre_su_ficha_sin_ia(dm):
    m = await dm(_payload())
    await _etiquetar(m, programas=[1])
    assert any(MAESTRIA in t for t in _textos(await _correr(m))) and m.llm.cantidad == 0


async def test_un_dm_sobre_una_publicacion_con_varios_programas_ofrece_las_opciones(dm):
    m = await dm(_payload())
    await _etiquetar(m, programas=[1, 2])
    mensajes = await _correr(m)
    assert [o.titulo for o in _opciones(mensajes)][:2] == [MAESTRIA, SALUD]


async def test_un_dm_sobre_una_publicacion_con_eventos_muestra_el_evento_y_su_boton_de_inscripcion(dm):
    m = await dm(_payload(), eventos=[_charla()])
    await _etiquetar(m, eventos=[50])
    mensajes = await _correr(m)
    assert any(CHARLA in t for t in _textos(mensajes))
    assert "https://flacso.edu.uy/e/50/insc" in [o.url for o in _opciones(mensajes)]


async def test_un_dm_sobre_una_publicacion_con_programa_y_evento_muestra_las_dos_cosas(dm):
    m = await dm(_payload(), eventos=[_charla()])
    await _etiquetar(m, programas=[1], eventos=[50])
    mensajes = await _correr(m)
    assert [o.titulo for o in _opciones(mensajes)] == [MAESTRIA]  # la lista de programas
    # Instagram no mezcla botones de enlace con la lista: el enlace de inscripción queda en el texto.
    assert any("https://flacso.edu.uy/e/50/insc" in t for t in _textos(mensajes))


async def test_un_dm_sobre_una_publicacion_sin_vinculo_hace_lo_de_hoy(dm):
    m = await dm(_payload(texto=None))
    await m.e.store.insertar(MEDIA_ID, estado="sin_vinculo")
    assert vistas.TEXTO_REFERENCIA_ACLARAR in _textos(await _correr(m))


async def test_un_disparador_explicito_de_la_publicacion_gana_sobre_las_etiquetas(dm):
    m = await dm(_payload())
    await _etiquetar(m, programas=[1])
    await m.disparadores.guardar(Disparador("post", (), "ficha_programa", {"programa": SALUD}, MEDIA_ID))
    textos = _textos(await _correr(m))
    assert any(SALUD in t for t in textos) and not any(MAESTRIA in t for t in textos)


def _instagram_con_la_propia():
    from asistente.infrastructure.meta.models import PublicacionMeta

    instagram = InstagramFalso()
    instagram.por_id[MEDIA_ID] = PublicacionMeta(MEDIA_ID, "Convocatoria", "https://www.instagram.com/p/X/", "", "")
    return instagram


async def test_un_dm_sobre_una_publicacion_desconocida_la_registra_y_avisa_por_telegram(dm):
    m = await dm(_payload(), instagram=_instagram_con_la_propia())
    await _correr(m)
    await asyncio.gather(*m.e.servicio._tareas)
    assert (await m.e.store.obtener(MEDIA_ID))["estado"] == "preguntada" and len(m.e.telegram.mensajes) == 1


async def test_un_dm_sobre_un_reel_con_id_numerico_tambien_se_registra(dm):
    m = await dm(_payload("ig_reel"), instagram=_instagram_con_la_propia())
    await _correr(m)
    await asyncio.gather(*m.e.servicio._tareas)
    assert await m.e.store.obtener(MEDIA_ID) is not None


async def test_un_dm_que_llega_por_un_enlace_se_registra_con_el_id_que_da_graph(dm):
    payload = _payload()
    payload["entry"][0]["messaging"][0]["message"]["attachments"] = [
        {"type": "share", "payload": {"url": "https://www.instagram.com/p/COD111/?igsh=x"}}]
    from asistente.infrastructure.meta.models import PublicacionMeta

    instagram = InstagramFalso()
    instagram.por_id["COD111"] = instagram.por_id["456"] = PublicacionMeta(
        "456", "Epígrafe", "https://www.instagram.com/p/COD111/", "", "")
    m = await dm(payload, instagram=instagram)
    await _correr(m)
    await asyncio.gather(*m.e.servicio._tareas)
    assert await m.e.store.obtener("456") is not None


@pytest.mark.parametrize("caso", ["historia", "anuncio"])
async def test_un_dm_sobre_una_historia_o_un_anuncio_sin_media_id_no_se_registra(dm, caso):
    nombre = "instagram_respuesta_historia" if caso == "historia" else "instagram_anuncio_click_to_direct"
    payload = json.loads((Path(__file__).parents[2] / "fixtures" / "meta" / f"{nombre}.json").read_text(encoding="utf-8"))
    m = await dm(payload)
    await m.consumidor.paso()
    await asyncio.gather(*m.e.servicio._tareas)
    assert await m.e.store.listar() == [] and m.e.telegram.mensajes == []


# --- Epígrafe y disparadores globales (lo de hoy, cuando no hay etiquetas) ----------------------------


async def test_sin_etiquetas_varios_programas_en_el_epigrafe_ofrecen_las_opciones():
    async def por_titulo():
        return [MAESTRIA, SALUD, MAESTRIA]

    d = await resolver_publicacion("info", "P9", [], None, por_titulo=por_titulo)
    assert (d.disparador.respuesta, d.disparador.parametros) == ("elegir_programa", {"programas": [MAESTRIA, SALUD]})


async def test_si_el_epigrafe_falla_se_prueba_con_la_clasificacion_por_publicacion():
    async def rota():
        raise RuntimeError("boom")

    async def clasificar(publicacion_id):
        return [SALUD]

    d = await resolver_publicacion("info", "P9", [], clasificar, por_titulo=rota)
    assert d.disparador.parametros == {"programa": SALUD}


async def test_si_tambien_falla_la_clasificacion_por_publicacion_pregunta_como_hoy():
    async def rota(*args):
        raise RuntimeError("boom")

    d = await resolver_publicacion("info", "P9", [], rota)
    assert d.disparador is None and d.accion == "aclarar"


async def test_un_dm_con_un_disparador_global_de_programa_usa_ese_programa():
    global_ = Disparador("g", ("género",), "ficha_programa", {"programa": MAESTRIA})
    d = await resolver_publicacion("género", "999", [global_], None, desde_mensaje=True)
    assert d.disparador is global_


@pytest.mark.parametrize("disparador,motivo", [
    (Disparador(" ", ("a",), "ficha_programa", {"programa": "X"}), "Falta el identificador."),
    (Disparador("x", ("a", " "), "ficha_programa", {"programa": "X"}), "Hay una palabra clave vacía."),
])
def test_validar_disparador_explica_por_que_no_se_puede_guardar(disparador, motivo):
    from asistente.application.comentarios import validar_disparador

    assert validar_disparador(disparador) == motivo


async def test_un_dm_que_comparte_una_publicacion_ajena_no_se_registra_ni_avisa(dm):
    m = await dm(_payload())
    await _correr(m)
    await asyncio.gather(*m.e.servicio._tareas)
    assert await m.e.store.obtener(MEDIA_ID) is None and m.e.telegram.mensajes == []


async def test_vinculos_pide_el_mismo_limite_de_eventos_que_el_panel():
    from asistente.application.respuestas.base import Contexto
    from asistente.application.respuestas.institucional import PlantillaEventos, PlantillaVinculosPublicacion

    pedidos = []

    class Listar:
        async def ejecutar(self, consulta, solo_proximos, limite):
            pedidos.append(limite)
            return []

    plantilla = PlantillaVinculosPublicacion(SimpleNamespace(opciones=lambda programas: _vacio()), PlantillaEventos(Listar()), Listar())
    await plantilla.ejecutar(plantilla.Params(eventos=[50]), Contexto.__new__(Contexto))
    assert pedidos == [100]


async def _vacio():
    return ()
