"""`MetaClient`: un test por camino de resultado de Graph. `httpx.MockTransport`, sin red."""

import hashlib
import hmac
import logging

import httpx
import pytest

from asistente.application.respuesta import Opcion
from asistente.infrastructure.meta import client as modulo_cliente
from asistente.infrastructure.meta.client import MetaClient, calcular_appsecret_proof
from asistente.infrastructure.meta.models import MetaCuenta, PublicacionMeta
from asistente.interfaces.presentacion import (
    MensajeBotones,
    MensajeLista,
    MensajeRespuestasRapidas,
    MensajeTexto,
)

IG = MetaCuenta("instagram", "ig1", "tok", "sec", "ver", "v26.0")
MS = MetaCuenta("messenger", "pg1", "tok", "sec", "ver", "v26.0")


def _cliente(manejador, cuenta=IG) -> MetaClient:
    return MetaClient(cuenta, httpx.AsyncClient(transport=httpx.MockTransport(manejador)))


def _responde(estado=200, **kw):
    return lambda request: httpx.Response(estado, **kw)


def _falla(error):
    def manejador(request):
        raise error

    return manejador


# --- ciclo de vida -----------------------------------------------------------------------------


async def test_close_cuando_el_http_es_propio_lo_cierra():
    cliente = MetaClient(IG)
    await cliente.close()
    assert cliente._http.is_closed


async def test_close_cuando_el_http_es_ajeno_no_lo_cierra():
    cliente = _cliente(_responde(json={}))
    await cliente.close()
    assert not cliente._http.is_closed
    await cliente._http.aclose()


# --- _post: enviar, responder_privado, responder_publico ---------------------------------------


async def test_enviar_cuando_graph_devuelve_message_id_es_enviada():
    cliente = _cliente(_responde(json={"message_id": "mid.1"}))
    r = await cliente.enviar("u1", MensajeTexto("hola"))
    assert (r.estado, r.message_id) == ("enviada", "mid.1")


async def test_responder_privado_arma_el_destinatario_por_comentario():
    vistos = []

    def manejador(request):
        vistos.append(request)
        return httpx.Response(200, json={"message_id": "m"})

    await _cliente(manejador).responder_privado("c1", "hola")
    assert vistos[0].url.path == "/v26.0/ig1/messages"
    assert b'"comment_id":"c1"' in vistos[0].content.replace(b" ", b"")
    assert vistos[0].headers["authorization"] == "Bearer tok"


async def test_responder_publico_usa_el_id_de_respuesta():
    r = await _cliente(_responde(json={"id": "r1"})).responder_publico("c1", "gracias")
    assert (r.estado, r.message_id) == ("enviada", "r1")


@pytest.mark.parametrize(
    ("manejador", "estado", "codigo"),
    [
        (_falla(httpx.ReadTimeout("x")), "incierta", "timeout"),
        (_falla(httpx.ConnectError("x")), "incierta", "error_transporte"),
        (_falla(RuntimeError("x")), "incierta", "error_transporte"),
        (_responde(json={"otro": 1}), "incierta", "2xx_sin_message_id"),
        (_responde(json={"message_id": "  "}), "incierta", "2xx_sin_message_id"),
        (_responde(content=b"no json"), "incierta", "2xx_sin_message_id"),
        (_responde(400, json={"error": {"code": 100, "error_subcode": 2534014}}), "rechazada", "http_400:2534014"),
        (_responde(400, json={"error": {"code": 190}}), "rechazada", "http_400:190"),
        (_responde(400, json={"error": {"code": True}}), "rechazada", "http_400"),
        (_responde(404, content=b"no json"), "rechazada", "http_404"),
        (_responde(503), "incierta", "http_503"),
    ],
)
async def test_enviar_clasifica_el_resultado_de_graph(manejador, estado, codigo):
    r = await _cliente(manejador).enviar("u1", MensajeTexto("hola"))
    assert (r.estado, r.codigo) == (estado, codigo)


# --- ocultar y eliminar comentarios ------------------------------------------------------------


@pytest.mark.parametrize("operacion", ["ocultar", "eliminar"])
@pytest.mark.parametrize(
    ("manejador", "estado", "codigo"),
    [
        (_responde(json={"success": True}), "enviada", ""),
        (_responde(json={"success": False}), "incierta", "2xx_sin_success"),
        (_responde(content=b"no json"), "incierta", "2xx_sin_success"),
        (_falla(httpx.ReadTimeout("x")), "incierta", "timeout"),
        (_falla(RuntimeError("x")), "incierta", "error_transporte"),
        (_responde(400, json={"error": {"code": 100}}), "rechazada", "http_400:100"),
        (_responde(400, json={"error": {"code": "x"}}), "rechazada", "http_400"),
        (_responde(400, content=b"no json"), "rechazada", "http_400"),
        (_responde(500), "incierta", "http_500"),
    ],
)
async def test_comentarios_clasifican_el_resultado(operacion, manejador, estado, codigo):
    cliente = _cliente(manejador)
    r = await (cliente.ocultar_comentario("c1") if operacion == "ocultar" else cliente.eliminar_comentario("c1"))
    assert (r.estado, r.codigo) == (estado, codigo)


async def test_ocultar_con_ocultar_falso_vuelve_a_mostrar():
    vistos = []

    def manejador(request):
        vistos.append(request.url.params["hide"])
        return httpx.Response(200, json={"success": True})

    await _cliente(manejador).ocultar_comentario("c1", ocultar=False)
    await _cliente(manejador).ocultar_comentario("c1")
    assert vistos == ["false", "true"]


# --- detalle_comentario ------------------------------------------------------------------------


async def test_detalle_comentario_devuelve_usuario_y_enlace():
    def manejador(request):
        if "username" in request.url.params["fields"]:
            return httpx.Response(200, json={"username": "ana"})
        return httpx.Response(200, json={"permalink": "https://www.instagram.com/p/X/"})

    assert await _cliente(manejador).detalle_comentario("c1", "p1") == ("ana", "https://www.instagram.com/p/X/")


@pytest.mark.parametrize(
    "manejador",
    [_responde(404, json={}), _responde(json={"username": 5, "permalink": 5}), _falla(RuntimeError("x"))],
)
async def test_detalle_comentario_cuando_falla_o_no_es_texto_devuelve_vacios(manejador):
    assert await _cliente(manejador).detalle_comentario("c1", "p1") == ("", "")


# --- obtener_publicacion -----------------------------------------------------------------------


async def test_obtener_publicacion_con_id_invalido_no_consulta():
    assert await _cliente(_falla(AssertionError("no debe llamar"))).obtener_publicacion("no-numerico") is None


async def test_obtener_publicacion_por_id_la_lee_y_la_guarda_en_cache():
    llamadas = []

    def manejador(request):
        llamadas.append(request)
        return httpx.Response(200, json={"caption": "Epígrafe", "permalink": "https://x"})

    cliente = _cliente(manejador)
    primera = await cliente.obtener_publicacion("123_456")
    segunda = await cliente.obtener_publicacion("123_456")
    assert primera == PublicacionMeta("123_456", "Epígrafe", "https://x", "", "")
    assert segunda is primera and len(llamadas) == 1


@pytest.mark.parametrize(
    "manejador",
    [_responde(404), _falla(httpx.ConnectError("x")), _responde(content=b"no json")],
)
async def test_obtener_publicacion_cuando_falla_devuelve_none_y_lo_recuerda_poco_tiempo(manejador):
    cliente = _cliente(manejador)
    assert await cliente.obtener_publicacion("123") is None
    assert cliente._cache_publicaciones[(False, "123")][1] is None


async def test_obtener_publicacion_cuando_la_cache_se_llena_descarta_la_mas_vieja():
    cliente = _cliente(_responde(json={"caption": "c"}))
    for n in range(257):
        await cliente.obtener_publicacion(str(n))
    assert len(cliente._cache_publicaciones) == 256
    assert (False, "0") not in cliente._cache_publicaciones


async def test_obtener_publicacion_cuando_la_cache_vencio_vuelve_a_consultar(monkeypatch):
    llamadas = []

    def manejador(request):
        llamadas.append(1)
        return httpx.Response(200, json={"caption": "c"})

    ahora = [1000.0]
    monkeypatch.setattr(modulo_cliente, "monotonic", lambda: ahora[0])
    cliente = _cliente(manejador)
    await cliente.obtener_publicacion("5")
    ahora[0] += 400
    await cliente.obtener_publicacion("5")
    assert len(llamadas) == 2


async def test_obtener_publicacion_por_codigo_busca_en_la_primera_pagina():
    datos = {"data": [{"id": "9", "permalink": "https://www.instagram.com/p/CODIGO1/"}]}
    publicacion = await _cliente(_responde(json=datos)).obtener_publicacion("CODIGO1", por_codigo=True)
    assert publicacion.id == "9"


async def test_obtener_publicacion_por_codigo_sin_coincidencia_devuelve_none():
    datos = {"data": [{"id": "9", "permalink": "https://www.instagram.com/p/OTRO123/"}]}
    assert await _cliente(_responde(json=datos)).obtener_publicacion("CODIGO1", por_codigo=True) is None


async def test_obtener_publicacion_cuando_excede_el_presupuesto_devuelve_none(monkeypatch):
    class _Plazo:
        async def __aenter__(self):
            raise TimeoutError

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(modulo_cliente.asyncio, "timeout", lambda s: _Plazo())
    assert await _cliente(_responde(json={})).obtener_publicacion("77") is None


# --- listar_publicaciones ----------------------------------------------------------------------


def _item(n):
    return {"id": str(n), "caption": f"c{n}", "permalink": f"https://i/p/{n}", "media_type": "IMAGE", "timestamp": "t"}


async def test_listar_publicaciones_recorre_paginas_hasta_que_no_hay_siguiente():
    paginas = iter([
        {"data": [_item(1), {"sin": "id"}, "x"], "paging": {"cursors": {"after": "A"}, "next": "u"}},
        {"data": [_item(2)], "paging": {"cursors": {"after": "B"}}},
    ])
    afters = []

    def manejador(request):
        afters.append(request.url.params.get("after"))
        return httpx.Response(200, json=next(paginas))

    lista, codigo = await _cliente(manejador).listar_publicaciones()
    assert ([p.id for p in lista], codigo, afters) == (["1", "2"], "", [None, "A"])
    assert lista[0].tipo == "IMAGE"


async def test_listar_publicaciones_cuando_meta_rechaza_un_campo_reintenta_con_menos():
    campos = []

    def manejador(request):
        campos.append(request.url.params["fields"])
        if len(campos) < 3:
            return httpx.Response(400, json={"error": {"code": 100}})
        return httpx.Response(200, json={"data": [_item(1)]})

    lista, codigo = await _cliente(manejador).listar_publicaciones()
    assert (len(lista), codigo) == (1, "")
    assert campos[-1] == "id,permalink"


async def test_listar_publicaciones_cuando_los_tres_intentos_dan_400_devuelve_el_codigo():
    lista, codigo = await _cliente(_responde(400, json={"error": {"code": 100}})).listar_publicaciones()
    assert (lista, codigo) == ([], "http_400:100")


@pytest.mark.parametrize(
    ("manejador", "codigo"),
    [
        (_falla(httpx.ReadTimeout("x")), "timeout"),
        (_falla(RuntimeError("x")), "error_transporte"),
        (_responde(500, content=b"no json"), "http_500"),
        (_responde(content=b"no json"), "respuesta_invalida"),
    ],
)
async def test_listar_publicaciones_cuando_falla_no_reintenta_y_devuelve_el_codigo(manejador, codigo):
    assert await _cliente(manejador).listar_publicaciones() == ([], codigo)


# --- _construir_body ---------------------------------------------------------------------------


def test_body_de_texto_en_messenger_agrega_el_tipo_de_mensaje():
    assert _cliente(_responde(), MS)._construir_body("u1", MensajeTexto("hola")) == {
        "recipient": {"id": "u1"}, "message": {"text": "hola"}, "messaging_type": "RESPONSE",
    }


def test_body_de_respuestas_rapidas_usa_el_valor_o_el_titulo_como_payload():
    body = _cliente(_responde())._construir_body(
        "u1", MensajeRespuestasRapidas("¿Cuál?", (Opcion("Uno", "1"), Opcion("Dos")))
    )
    assert body["message"]["quick_replies"] == [
        {"content_type": "text", "title": "Uno", "payload": "1"},
        {"content_type": "text", "title": "Dos", "payload": "Dos"},
    ]
    assert "messaging_type" not in body


def test_body_de_botones_distingue_enlaces_de_postbacks():
    body = _cliente(_responde())._construir_body(
        "u1", MensajeBotones("Elija", (Opcion("Carta", url="https://x"), Opcion("Más", "mas"), Opcion("Otro")))
    )
    botones = body["message"]["attachment"]["payload"]["buttons"]
    assert botones == [
        {"type": "web_url", "url": "https://x", "title": "Carta"},
        {"type": "postback", "title": "Más", "payload": "mas"},
        {"type": "postback", "title": "Otro", "payload": "Otro"},
    ]


def test_body_de_lista_agrega_subtitulo_solo_si_hay_detalle():
    body = _cliente(_responde())._construir_body(
        "u1", MensajeLista("Opciones", (Opcion("A", "a", detalle="detalle"), Opcion("B")))
    )
    a, b = body["message"]["attachment"]["payload"]["elements"]
    assert a["subtitle"] == "detalle" and "subtitle" not in b
    assert b["buttons"][0]["payload"] == "B"


def test_body_de_un_mensaje_desconocido_cae_a_texto():
    class Raro:
        texto = "hola"

    class SinTexto:
        def __str__(self):
            return "plano"

    cliente = _cliente(_responde())
    assert cliente._construir_body("u1", Raro())["message"] == {"text": "hola"}
    assert cliente._construir_body("u1", SinTexto())["message"] == {"text": "plano"}


async def test_listar_publicaciones_cuando_el_codigo_interno_no_es_numerico_usa_solo_el_http():
    manejador = _responde(500, json={"error": {"code": "x"}})
    assert await _cliente(manejador).listar_publicaciones() == ([], "http_500")


async def test_listar_publicaciones_con_una_sola_pagina_pedida_se_detiene_aunque_haya_mas():
    datos = {"data": [_item(1)], "paging": {"cursors": {"after": "A"}, "next": "u"}}
    lista, _ = await _cliente(_responde(json=datos)).listar_publicaciones(paginas=1)
    assert [p.id for p in lista] == ["1"]


# --- appsecret_proof y seguridad de transporte -------------------------------------------------


def test_calcular_appsecret_proof_produce_hmac_sha256_y_omite_si_falta_dato():
    esperado = hmac.new(b"sec_ig", b"tok_ig", hashlib.sha256).hexdigest()
    assert calcular_appsecret_proof("tok_ig", "sec_ig") == esperado
    assert calcular_appsecret_proof("tok_ig", "otro_sec") != esperado
    assert calcular_appsecret_proof("otro_tok", "sec_ig") != esperado
    assert calcular_appsecret_proof("", "sec_ig") == ""
    assert calcular_appsecret_proof("tok_ig", "") == ""


async def test_todas_las_operaciones_envian_appsecret_proof_y_nunca_access_token_en_url():
    pedidos: list[httpx.Request] = []

    def manejador(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"data": [_item(1)]})
        if request.url.path.endswith("/p1"):
            return httpx.Response(200, json={"permalink": "https://www.instagram.com/p/X/"})
        if request.url.path.endswith("/c1") and request.method == "GET":
            return httpx.Response(200, json={"username": "ana"})
        if request.url.path.endswith("/m1"):
            return httpx.Response(200, json={"caption": "Hola", "permalink": "https://www.instagram.com/p/Y/"})
        if request.url.path.endswith("/replies"):
            return httpx.Response(200, json={"id": "r1"})
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json={"message_id": "mid.1"})
        return httpx.Response(200, json={"success": True})

    cliente = _cliente(manejador, MS)
    await cliente.enviar("u1", MensajeTexto("hola"))
    await cliente.responder_privado("c1", "hola")
    await cliente.responder_publico("c1", "gracias")
    await cliente.ocultar_comentario("c1")
    await cliente.eliminar_comentario("c1")
    await cliente.detalle_comentario("c1", "p1")
    await cliente.obtener_publicacion("999")
    await cliente.listar_publicaciones(paginas=1)

    esperado = calcular_appsecret_proof("tok", "sec")
    assert len(pedidos) == 9
    for req in pedidos:
        assert req.url.host == "graph.facebook.com"
        assert req.url.params["appsecret_proof"] == esperado
        assert "access_token" not in req.url.params
        assert req.headers["authorization"] == "Bearer tok"


async def test_instagram_y_messenger_separan_host_y_politica_de_appsecret_proof():
    ig = MetaCuenta("instagram", "ig1", "tok_ig_login", "sec_ig_login", "ver", "v25.0")
    ms = MetaCuenta("messenger", "pg1", "tok_fb_page", "sec_fb_page", "ver", "v25.0")
    pedidos: list[httpx.Request] = []

    def manejador(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        return httpx.Response(200, json={"message_id": "m1"})

    await _cliente(manejador, ig).enviar("u1", MensajeTexto("hola ig"))
    await _cliente(manejador, ms).enviar("u2", MensajeTexto("hola fb"))

    assert len(pedidos) == 2
    assert pedidos[0].url.host == "graph.instagram.com"
    assert pedidos[0].headers["authorization"] == "Bearer tok_ig_login"
    assert "appsecret_proof" not in pedidos[0].url.params
    assert "access_token" not in pedidos[0].url.params
    assert pedidos[1].url.host == "graph.facebook.com"
    assert pedidos[1].headers["authorization"] == "Bearer tok_fb_page"
    assert pedidos[1].url.params["appsecret_proof"] == calcular_appsecret_proof("tok_fb_page", "sec_fb_page")
    assert "access_token" not in pedidos[1].url.params


@pytest.mark.parametrize(
    ("token", "secreto"),
    [("tok", ""), ("", "sec"), ("", "")],
)
async def test_sin_app_secret_o_sin_token_no_agrega_appsecret_proof(token, secreto):
    pedidos: list[httpx.Request] = []

    def manejador(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        return httpx.Response(200, json={"message_id": "m1"})

    cuenta = MetaCuenta("messenger", "pg1", token, secreto, "ver", "v25.0")
    await _cliente(manejador, cuenta).enviar("u1", MensajeTexto("hola"))
    assert "appsecret_proof" not in pedidos[0].url.params
    assert "access_token" not in pedidos[0].url.params


async def test_rechazo_de_firma_invalida_y_repr_no_filtran_credenciales_en_resultado_ni_logs(caplog):
    cuenta = MetaCuenta("messenger", "pg1", "TOKEN_SUPER_SECRETO", "SECRETO_SUPER_PRIVADO", "ver", "v25.0")
    assert "TOKEN_SUPER_SECRETO" not in repr(cuenta)
    assert "SECRETO_SUPER_PRIVADO" not in repr(cuenta)

    def manejador(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("appsecret_proof") != "firma_esperada":
            return httpx.Response(400, json={
                "error": {"code": 100, "message": "Invalid appsecret_proof provided in the API argument"}
            })
        return httpx.Response(200, json={"message_id": "m1"})

    with caplog.at_level(logging.DEBUG):
        resultado = await _cliente(manejador, cuenta).enviar("u1", MensajeTexto("hola"))

    assert resultado.estado == "rechazada"
    assert resultado.codigo == "http_400:100"
    assert "TOKEN_SUPER_SECRETO" not in repr(resultado)
    assert "SECRETO_SUPER_PRIVADO" not in repr(resultado)
    assert "TOKEN_SUPER_SECRETO" not in caplog.text
    assert "SECRETO_SUPER_PRIVADO" not in caplog.text


# --- listar_anuncios (publicaciones de anuncios de la Página) ----------------------------------


async def test_listar_anuncios_lee_ads_posts_con_los_campos_de_facebook():
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return httpx.Response(200, json={"data": [{
            "id": "pg1_9", "message": "Diplomado", "permalink_url": "https://www.facebook.com/x/posts/9",
            "created_time": "2026-12-01T10:00:00+0000",
        }]})

    lista, codigo = await _cliente(manejador, MS).listar_anuncios()
    assert codigo == "" and pedidos[0].url.path.endswith("/pg1/ads_posts")
    assert pedidos[0].url.params["fields"] == "id,message,permalink_url,created_time"
    assert "appsecret_proof" in pedidos[0].url.params
    p = lista[0]
    assert (p.id, p.titulo, p.permalink, p.fecha) == (
        "pg1_9", "Diplomado", "https://www.facebook.com/x/posts/9", "2026-12-01T10:00:00+0000")


async def test_listar_anuncios_sin_permiso_devuelve_el_codigo_sin_reintentar():
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        return httpx.Response(403, json={"error": {"code": 200}})

    assert await _cliente(manejador, MS).listar_anuncios() == ([], "http_403:200")
    assert len(pedidos) == 1


async def test_listar_anuncios_si_rechaza_campos_reintenta_con_lo_minimo():
    campos = []

    def manejador(request):
        campos.append(request.url.params["fields"])
        if len(campos) == 1:
            return httpx.Response(400, json={"error": {"code": 100}})
        return httpx.Response(200, json={"data": [{"id": "pg1_9", "permalink_url": "https://f/9"}]})

    lista, codigo = await _cliente(manejador, MS).listar_anuncios()
    assert campos == ["id,message,permalink_url,created_time", "id,permalink_url"]
    assert (codigo, lista[0].permalink, lista[0].titulo) == ("", "https://f/9", "")
