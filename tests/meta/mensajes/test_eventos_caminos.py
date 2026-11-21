"""`normalizar_eventos`: un test por camino de descarte y de extracción. Sin red."""

import pytest

from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.infrastructure.meta.models import MetaCuenta

CUENTA_IG = MetaCuenta("instagram", "ig1", "t", "s", "v", "v26.0")
CUENTA_MS = MetaCuenta("messenger", "pg1", "t", "s", "v", "v26.0")
TS = 1_760_000_000_000


def _item(mensaje=None, *, cuenta=CUENTA_IG, **extra):
    item = {"sender": {"id": "u1"}, "recipient": {"id": cuenta.account_id}, "timestamp": TS, **extra}
    if mensaje is not None:
        item["message"] = mensaje
    return item


def _payload(*items, cuenta=CUENTA_IG):
    objeto = "page" if cuenta.channel == "messenger" else "instagram"
    return {"object": objeto, "entry": [{"id": cuenta.account_id, "messaging": list(items)}]}


def _uno(item, cuenta=CUENTA_IG):
    eventos = normalizar_eventos(_payload(item, cuenta=cuenta), cuenta)
    assert len(eventos) == 1
    return eventos[0]


def _ninguno(item, cuenta=CUENTA_IG):
    assert normalizar_eventos(_payload(item, cuenta=cuenta), cuenta) == []


# --- estructura general ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        "no es un dict",
        {"object": "page", "entry": []},  # objeto de otro canal
        {"object": "instagram", "entry": "no es lista"},
        {"object": "instagram", "entry": ["no es dict", {"id": "otra", "messaging": []}, {"id": "ig1"}]},
        {"object": "instagram", "entry": [{"id": "ig1", "messaging": "no es lista"}]},
    ],
)
def test_normalizar_cuando_el_payload_es_invalido_no_devuelve_eventos(payload):
    assert normalizar_eventos(payload, CUENTA_IG) == []


def test_normalizar_en_messenger_acepta_el_objeto_page():
    assert _uno(_item({"mid": "m1", "text": "hola"}, cuenta=CUENTA_MS), CUENTA_MS).channel == "messenger"


@pytest.mark.parametrize(
    "item",
    [
        "no es dict",
        {"sender": {"id": "u1"}, "recipient": "x", "timestamp": TS},
        {"sender": {"id": "u1"}, "recipient": {"id": "otra"}, "timestamp": TS, "message": {"mid": "m", "text": "x"}},
        {"sender": "x", "recipient": {"id": "ig1"}, "timestamp": TS},
        {"sender": {"id": ""}, "recipient": {"id": "ig1"}, "timestamp": TS},
        {"sender": {"id": "ig1"}, "recipient": {"id": "ig1"}, "timestamp": TS, "message": {"mid": "m", "text": "x"}},
        _item({"mid": "m", "text": "x"}, delivery={}),
        _item({"mid": "m", "text": "x"}, read={}),
        _item({"mid": "m", "text": "x"}, reaction={}),
        _item({"mid": "m", "text": "x", "is_echo": True}),
        _item({"mid": "m", "is_echo": True, "attachments": [{"type": "image", "payload": {"url": "u"}}]}),
    ],
)
def test_normalizar_descarta_items_ajenos_propios_ecos_y_recibos(item):
    _ninguno(item)


@pytest.mark.parametrize("ts", [None, 0, -5, "abc", 10**30])
def test_normalizar_cuando_el_timestamp_falta_o_es_invalido_descarta(ts):
    item = _item({"mid": "m", "text": "x"})
    item["timestamp"] = ts
    if ts is None:
        del item["timestamp"]
    _ninguno(item)


class _Explota:
    def __str__(self):
        raise RuntimeError("no se puede")


def test_normalizar_cuando_un_item_lanza_descarta_solo_ese():
    malo = _item({"mid": "m", "text": "x"})
    malo["sender"] = {"id": _Explota()}
    bueno = _item({"mid": "m2", "text": "hola"})
    eventos = normalizar_eventos(_payload(malo, bueno), CUENTA_IG)
    assert [e.event_id for e in eventos] == ["m2"]


@pytest.mark.parametrize("tipo", ["image", "audio", "file", "video"])
def test_adjunto_sin_texto_es_un_evento_de_texto_vacio_marcado_como_adjunto(tipo):
    e = _uno(_item({"mid": "m1", "attachments": [{"type": tipo, "payload": {"url": "u"}}]}))
    assert (e.text, e.referencia_tipo, e.event_id, e.solo_atribucion) == ("", "adjunto", "m1", False)


def test_adjunto_con_texto_sigue_siendo_un_mensaje_de_texto_normal():
    e = _uno(_item({"mid": "m1", "text": "mirá", "attachments": [{"type": "image", "payload": {}}]}))
    assert (e.text, e.referencia_tipo) == ("mirá", "")


# --- texto, quick replies y postbacks ----------------------------------------------------------


def test_mensaje_de_texto_se_normaliza_con_su_mid():
    e = _uno(_item({"mid": " m1 ", "text": "hola"}))
    assert (e.event_id, e.text, e.user_id, e.account_id, e.solo_atribucion) == ("m1", "hola", "u1", "ig1", False)
    assert len(e.key) == 64


def test_quick_reply_tiene_prioridad_sobre_el_texto():
    e = _uno(_item({"mid": "m1", "text": "Título", "quick_reply": {"payload": "ficha:7"}}))
    assert e.text == "ficha:7"


@pytest.mark.parametrize(
    "mensaje",
    [{"text": "sin mid"}, {"mid": "m1", "text": ""}, {"mid": "m1"}, {"attachments": [{"type": "image"}]}],
)
def test_mensaje_sin_mid_o_sin_texto_ni_referencia_se_descarta(mensaje):
    _ninguno(_item(mensaje))


def test_postback_usa_el_payload_como_texto_y_su_propio_mid():
    e = _uno(_item(None, postback={"mid": "pb1", "payload": "opcion-2"}))
    assert (e.event_id, e.text) == ("pb1", "opcion-2")


def test_postback_sin_mid_genera_un_identificador_local_distinto_por_pulsacion():
    uno = _uno(_item(None, postback={"payload": "opcion-2"}))
    otro_item = _item(None, postback={"payload": "opcion-2"})
    otro_item["timestamp"] = TS + 1
    otro = _uno(otro_item)
    assert uno.event_id.startswith("local-postback-")
    assert uno.key != otro.key


def test_postback_sin_payload_se_descarta():
    _ninguno(_item(None, postback={"payload": "  "}))
    _ninguno(_item(None, postback="no es dict"))


# --- referencias a contenido -------------------------------------------------------------------


def test_respuesta_a_una_historia_por_id_es_referencia_de_historia():
    e = _uno(_item({"mid": "m", "text": "info", "reply_to": {"story": {"id": 555}}}))
    assert (e.referencia_tipo, e.referencia_id) == ("historia", "555")


def test_respuesta_a_una_historia_solo_con_url_es_referencia_de_historia_sin_id():
    e = _uno(_item({"mid": "m", "text": "info", "reply_to": {"story": {"url": "https://x"}}}))
    assert (e.referencia_tipo, e.referencia_id) == ("historia", "")


def _adjuntos(*adjuntos, texto=""):
    mensaje = {"mid": "m", "attachments": list(adjuntos)}
    if texto:
        mensaje["text"] = texto
    return _item(mensaje)


def test_adjunto_ig_post_gana_sobre_un_share_anterior():
    e = _uno(_adjuntos(
        {"type": "share", "payload": {"url": "https://www.instagram.com/p/AAAAA/"}},
        {"type": "ig_post", "payload": {"ig_post_media_id": 99, "title": "Epígrafe"}},
    ))
    assert (e.referencia_tipo, e.referencia_id, e.referencia_titulo) == ("publicacion", "99", "Epígrafe")


def test_adjunto_reel_y_luego_share_conserva_el_primero():
    e = _uno(_adjuntos(
        {"type": "ig_reel", "payload": {"reel_video_id": "r1"}},
        {"type": "share", "payload": {"url": "https://www.instagram.com/p/BBBBB/"}},
    ))
    assert (e.referencia_tipo, e.referencia_id) == ("reel", "r1")


def test_adjunto_con_enlace_de_instagram_extrae_el_codigo_de_la_publicacion():
    e = _uno(_adjuntos({"type": "share", "payload": {"url": "https://www.instagram.com/reel/CODIGO1/"}}))
    assert (e.referencia_tipo, e.referencia_codigo) == ("publicacion", "CODIGO1")


def test_adjuntos_mal_formados_o_vacios_no_generan_evento():
    _ninguno(_item({"mid": "m", "attachments": "no es lista"}))
    _ninguno(_item({"mid": "m", "attachments": []}))


def test_mencion_de_historia_sin_texto_se_descarta_y_con_texto_se_conserva():
    mencion = {"type": "story_mention", "payload": {"url": "https://cdn/x"}}
    _ninguno(_adjuntos(mencion))
    assert _uno(_adjuntos(mencion, texto="gracias")).referencia_tipo == "mencion_historia"


def test_adjunto_con_referencia_y_sin_texto_igual_genera_un_mensaje_vacio():
    e = _uno(_adjuntos({"type": "ig_post", "payload": {"ig_post_media_id": "7"}}))
    assert (e.text, e.referencia_tipo) == ("", "publicacion")


# --- anuncios ----------------------------------------------------------------------------------


def test_mensaje_con_referral_de_anuncio_toma_el_id_del_anuncio_y_su_ref():
    e = _uno(_item({
        "mid": "m", "text": "hola",
        "referral": {"source": "ADS", "ad_id": "A1", "ref": "campania", "ads_context_data": {"post_id": 3, "ad_title": "T"}},
    }))
    assert (e.referencia_tipo, e.referencia_id, e.referencia_titulo, e.referencia_post_id, e.referencia_ref) == (
        "anuncio", "A1", "T", "3", "campania",
    )


def test_referral_sin_id_de_anuncio_usa_el_id_de_la_publicacion():
    e = _uno(_item({"mid": "m", "text": "hola"}, referral={"ads_context_data": {"post_id": "P9"}}))
    assert (e.referencia_tipo, e.referencia_id) == ("anuncio", "P9")


def test_referral_aislado_es_un_evento_solo_de_atribucion():
    e = _uno(_item(None, referral={"source": "ADS", "ad_id": "A1"}))
    assert (e.solo_atribucion, e.text, e.event_id.startswith("local-referral-")) == (True, "", True)


def test_postback_get_started_con_anuncio_conserva_el_texto_del_mensaje():
    e = _uno(_item(
        {"mid": "m", "text": "quiero info", "referral": {"ad_id": "A1"}},
        postback={"mid": "pb", "payload": "GET_STARTED"},
    ))
    assert (e.text, e.event_id, e.referencia_tipo) == ("quiero info", "pb", "anuncio")


def test_postback_con_anuncio_que_no_es_get_started_usa_el_payload():
    e = _uno(_item(None, postback={"mid": "pb", "payload": "opcion", "referral": {"ad_id": "A1"}}))
    assert (e.text, e.referencia_tipo) == ("opcion", "anuncio")
