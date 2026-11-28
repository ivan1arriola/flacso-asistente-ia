"""Pruebas unitarias para la capa de transporte Meta (Instagram y Messenger).

Verifica modelos, seguridad HMAC y desafío, normalización de eventos y cliente HTTP
simulado con httpx.MockTransport (sin llamadas a la red).
"""

from datetime import datetime, timezone
import hashlib
import hmac
import json
from typing import Any
import pytest
import httpx

from asistente.application.respuesta import Opcion
from asistente.infrastructure.meta.client import MetaClient, calcular_appsecret_proof
from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.infrastructure.meta.models import EventoMeta, MetaCuenta, ResultadoEnvio
from asistente.infrastructure.meta.seguridad import verificar_challenge, verificar_firma
from asistente.interfaces.presentacion import (
    MensajeBotones,
    MensajeLista,
    MensajeRespuestasRapidas,
    MensajeTexto,
)


# --- 1. Modelos de datos -----------------------------------------------------------


def test_meta_cuenta_oculta_secretos_en_repr() -> None:
    cuenta = MetaCuenta(
        channel="instagram",
        account_id="ig_12345",
        access_token="secreto_token_acceso",
        app_secret="secreto_app_meta",
        verify_token="secreto_verify",
        api_version="v21.0",
    )
    repr_str = repr(cuenta)
    assert "ig_12345" in repr_str
    assert "instagram" in repr_str
    assert "v21.0" in repr_str
    assert "secreto_token_acceso" not in repr_str
    assert "secreto_app_meta" not in repr_str
    assert "secreto_verify" not in repr_str


def test_evento_meta_conversation_id() -> None:
    evento = EventoMeta(
        key="instagram:ig_123:message:mid_001",
        event_id="mid_001",
        channel="instagram",
        account_id="ig_123",
        user_id="usr_456",
        text="hola",
        occurred_at=datetime(2026, 11, 1, 12, 0, 0, tzinfo=timezone.utc),
    )
    assert evento.conversation_id == "instagram:ig_123:usr_456"


def test_resultado_envio_valores_por_defecto() -> None:
    resultado = ResultadoEnvio(estado="rechazada")
    assert resultado.estado == "rechazada"
    assert resultado.message_id == ""
    assert resultado.codigo == ""


# --- 2. Seguridad: HMAC SHA256 y Verificación de Challenge -------------------------


def test_verificar_firma_valida() -> None:
    secreto = "clave_secreta_webhook"
    cuerpo = b'{"object":"page","entry":[]}'
    hash_esperado = hmac.new(secreto.encode("utf-8"), cuerpo, hashlib.sha256).hexdigest()
    firma = f"sha256={hash_esperado}"

    assert verificar_firma(cuerpo, firma, secreto) is True


def test_verificar_firma_invalida_o_alterada() -> None:
    secreto = "clave_secreta_webhook"
    cuerpo = b'{"object":"page","entry":[]}'
    firma_incorrecta = "sha256=0000000000000000000000000000000000000000000000000000000000000000"

    assert verificar_firma(cuerpo, firma_incorrecta, secreto) is False
    assert verificar_firma(b'{"cuerpo":"alterado"}', "sha256=123", secreto) is False


def test_verificar_firma_rechaza_casos_borde() -> None:
    cuerpo = b'{"test": 1}'
    assert verificar_firma(cuerpo, None, "secreto") is False
    assert verificar_firma(cuerpo, "", "secreto") is False
    assert verificar_firma(cuerpo, "sin_prefijo", "secreto") is False
    assert verificar_firma(cuerpo, "sha256=", "secreto") is False
    # Secreto vacío
    assert verificar_firma(cuerpo, "sha256=abc", "") is False
    assert verificar_firma(cuerpo, "sha256=abc", "   ") is False


def test_verificar_challenge_correcto() -> None:
    token_esperado = "mi_token_verificacion"
    challenge = "challenge_123456789"
    res = verificar_challenge("subscribe", token_esperado, challenge, token_esperado)
    assert res == challenge


def test_verificar_challenge_invalido() -> None:
    token_esperado = "mi_token_verificacion"
    challenge = "challenge_123456789"

    # Modo distinto a subscribe
    assert verificar_challenge("unsubscribe", token_esperado, challenge, token_esperado) is None
    # Token incorrecto
    assert verificar_challenge("subscribe", "token_falso", challenge, token_esperado) is None
    # Secreto o token esperado vacío
    assert verificar_challenge("subscribe", token_esperado, challenge, "") is None
    assert verificar_challenge("subscribe", token_esperado, challenge, "   ") is None
    # Argumentos vacíos
    assert verificar_challenge("", token_esperado, challenge, token_esperado) is None
    assert verificar_challenge("subscribe", "", challenge, token_esperado) is None


# --- 3. Normalización de eventos ---------------------------------------------------


@pytest.fixture
def cuenta_instagram() -> MetaCuenta:
    return MetaCuenta(
        channel="instagram",
        account_id="ig_flacso_id",
        access_token="tok_ig",
        app_secret="sec_ig",
        verify_token="ver_ig",
        api_version="v21.0",
    )


@pytest.fixture
def cuenta_messenger() -> MetaCuenta:
    return MetaCuenta(
        channel="messenger",
        account_id="fb_page_flacso_id",
        access_token="tok_fb",
        app_secret="sec_fb",
        verify_token="ver_fb",
        api_version="v21.0",
    )


def test_normalizar_mensaje_texto_messenger(cuenta_messenger: MetaCuenta) -> None:
    payload = {
        "object": "page",
        "entry": [
            {
                "id": "fb_page_flacso_id",
                "time": 1700000000000,
                "messaging": [
                    {
                        "sender": {"id": "usuario_messenger_1"},
                        "recipient": {"id": "fb_page_flacso_id"},
                        "timestamp": 1700000000000,
                        "message": {
                            "mid": "mid.fb.12345",
                            "text": "¿Qué maestrías tienen?",
                        },
                    }
                ],
            }
        ],
    }

    eventos = normalizar_eventos(payload, cuenta_messenger)
    assert len(eventos) == 1
    ev = eventos[0]
    assert ev.channel == "messenger"
    assert ev.account_id == "fb_page_flacso_id"
    assert ev.user_id == "usuario_messenger_1"
    assert ev.text == "¿Qué maestrías tienen?"
    assert ev.event_id == "mid.fb.12345"
    assert len(ev.key) == 64
    assert ev.conversation_id == "messenger:fb_page_flacso_id:usuario_messenger_1"
    assert ev.occurred_at == datetime.fromtimestamp(1700000000.0, tz=timezone.utc)


def test_normalizar_quick_reply_prioriza_payload(cuenta_instagram: MetaCuenta) -> None:
    payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "ig_flacso_id",
                "messaging": [
                    {
                        "sender": {"id": "usuario_ig_2"},
                        "recipient": {"id": "ig_flacso_id"},
                        "timestamp": 1700000005000,
                        "message": {
                            "mid": "mid.ig.67890",
                            "text": "Ver diplomados",
                            "quick_reply": {
                                "payload": "SELECCION_DIPLOMADOS",
                            },
                        },
                    }
                ],
            }
        ],
    }

    eventos = normalizar_eventos(payload, cuenta_instagram)
    assert len(eventos) == 1
    ev = eventos[0]
    assert ev.channel == "instagram"
    assert ev.text == "SELECCION_DIPLOMADOS"
    assert len(ev.key) == 64


@pytest.mark.parametrize("modo", ["texto", "quick_reply", "postback"])
def test_conserva_el_tipo_de_entrada_al_normalizar_el_valor_legado(cuenta_instagram: MetaCuenta, modo: str):
    valor = "Sí, confirmo el envío"
    entrada = {
        "sender": {"id": "usuario_ig"},
        "recipient": {"id": cuenta_instagram.account_id},
        "timestamp": 1700000005000,
    }
    if modo == "postback":
        entrada["postback"] = {"mid": "m.1", "payload": valor}
    else:
        entrada["message"] = {"mid": "m.1", "text": valor}
        if modo == "quick_reply":
            entrada["message"]["quick_reply"] = {"payload": valor}
    payload = {"object": "instagram", "entry": [{"id": cuenta_instagram.account_id, "messaging": [entrada]}]}
    [evento] = normalizar_eventos(payload, cuenta_instagram)
    assert evento.text == valor
    assert evento.tipo_entrada == ("message" if modo == "texto" else modo)


def test_normalizar_postback(cuenta_messenger: MetaCuenta) -> None:
    payload = {
        "object": "page",
        "entry": [
            {
                "id": "fb_page_flacso_id",
                "messaging": [
                    {
                        "sender": {"id": "usuario_fb_3"},
                        "recipient": {"id": "fb_page_flacso_id"},
                        "timestamp": 1700000010000,
                        "postback": {
                            "mid": "mid.postback.999",
                            "title": "Pedir información",
                            "payload": "ACCION_PEDIR_INFO_123",
                        },
                    }
                ],
            }
        ],
    }

    eventos = normalizar_eventos(payload, cuenta_messenger)
    assert len(eventos) == 1
    ev = eventos[0]
    assert ev.text == "ACCION_PEDIR_INFO_123"
    assert len(ev.key) == 64


def test_normalizar_eventos_ignora_casos_no_elegibles(cuenta_instagram: MetaCuenta) -> None:
    # 1. Objeto equivocado (page en cuenta instagram)
    payload_objeto_equivocado = {"object": "page", "entry": []}
    assert normalizar_eventos(payload_objeto_equivocado, cuenta_instagram) == []

    # 2. entry.id no coincide con la cuenta
    payload_entry_invalida = {
        "object": "instagram",
        "entry": [{"id": "otra_cuenta", "messaging": [{"message": {"text": "hola"}}]}]
    }
    assert normalizar_eventos(payload_entry_invalida, cuenta_instagram) == []

    # 3. recipient.id no coincide o sender.id es la propia cuenta
    payload_sender_propio = {
        "object": "instagram",
        "entry": [
            {
                "id": "ig_flacso_id",
                "messaging": [
                    {
                        "sender": {"id": "ig_flacso_id"},
                        "recipient": {"id": "ig_flacso_id"},
                        "timestamp": 1700000000000,
                        "message": {"mid": "mid.1", "text": "eco"},
                    }
                ],
            }
        ],
    }
    assert normalizar_eventos(payload_sender_propio, cuenta_instagram) == []

    # 4. Mensaje con is_echo: True
    payload_eco = {
        "object": "instagram",
        "entry": [
            {
                "id": "ig_flacso_id",
                "messaging": [
                    {
                        "sender": {"id": "usr_x"},
                        "recipient": {"id": "ig_flacso_id"},
                        "timestamp": 1700000000000,
                        "message": {"mid": "mid.2", "text": "eco", "is_echo": True},
                    }
                ],
            }
        ],
    }
    assert normalizar_eventos(payload_eco, cuenta_instagram) == []

    # 5. delivery / read / reaction
    payload_recibos = {
        "object": "instagram",
        "entry": [
            {
                "id": "ig_flacso_id",
                "messaging": [
                    {
                        "sender": {"id": "usr_x"},
                        "recipient": {"id": "ig_flacso_id"},
                        "timestamp": 1700000000000,
                        "delivery": {"mids": ["mid.3"], "watermark": 1700000000000},
                    },
                    {
                        "sender": {"id": "usr_x"},
                        "recipient": {"id": "ig_flacso_id"},
                        "timestamp": 1700000000000,
                        "read": {"watermark": 1700000000000},
                    },
                    {
                        "sender": {"id": "usr_x"},
                        "recipient": {"id": "ig_flacso_id"},
                        "timestamp": 1700000000000,
                        "reaction": {"reaction": "love"},
                    },
                ],
            }
        ],
    }
    assert normalizar_eventos(payload_recibos, cuenta_instagram) == []

    # 6. Adjuntos sin texto: ya no se ignoran, el núcleo avisa una vez (ver test_eventos_caminos)
    payload_adjunto_sin_texto = {
        "object": "instagram",
        "entry": [
            {
                "id": "ig_flacso_id",
                "messaging": [
                    {
                        "sender": {"id": "usr_x"},
                        "recipient": {"id": "ig_flacso_id"},
                        "timestamp": 1700000000000,
                        "message": {
                            "mid": "mid.4",
                            "attachments": [{"type": "image"}],
                        },
                    }
                ],
            }
        ],
    }
    [adjunto] = normalizar_eventos(payload_adjunto_sin_texto, cuenta_instagram)
    assert (adjunto.text, adjunto.referencia_tipo) == ("", "adjunto")

    # 7. Payload corrupto o no dict
    assert normalizar_eventos({}, cuenta_instagram) == []
    assert normalizar_eventos([], cuenta_instagram) == []  # type: ignore[arg-type]


# --- 4. Cliente HTTP MetaClient (MockTransport) -----------------------------------


@pytest.mark.asyncio
async def test_enviar_mensaje_texto_instagram_exitoso(cuenta_instagram: MetaCuenta) -> None:
    llamadas = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        data = json.loads(request.content)
        assert data["recipient"] == {"id": "user_ig_1"}
        assert data["message"] == {"text": "Hola desde FLACSO"}
        assert "messaging_type" not in data  # Instagram no incluye messaging_type
        return httpx.Response(200, json={"recipient_id": "user_ig_1", "message_id": "mid.resp.001"})

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        cliente = MetaClient(cuenta=cuenta_instagram, http=mock_http)
        res = await cliente.enviar("user_ig_1", MensajeTexto("Hola desde FLACSO"))
        await cliente.close()

    assert res.estado == "enviada"
    assert res.message_id == "mid.resp.001"
    assert len(llamadas) == 1
    req = llamadas[0]
    assert req.url.host == "graph.instagram.com"
    assert req.url.path == "/v21.0/ig_flacso_id/messages"
    assert "appsecret_proof" not in req.url.params
    assert "access_token" not in req.url.params
    assert req.headers["Authorization"] == "Bearer tok_ig"
    assert req.headers["Content-Type"] == "application/json"


@pytest.mark.asyncio
async def test_enviar_messenger_agrega_messaging_type(cuenta_messenger: MetaCuenta) -> None:
    llamadas = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        data = json.loads(request.content)
        assert data["messaging_type"] == "RESPONSE"
        assert data["recipient"] == {"id": "user_fb_1"}
        return httpx.Response(200, json={"message_id": "mid.fb.resp.001"})

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        cliente = MetaClient(cuenta=cuenta_messenger, http=mock_http)
        res = await cliente.enviar("user_fb_1", MensajeTexto("Respuesta Messenger"))
        await cliente.close()

    assert res.estado == "enviada"
    assert res.message_id == "mid.fb.resp.001"
    assert len(llamadas) == 1
    req = llamadas[0]
    assert req.url.host == "graph.facebook.com"
    assert req.url.path == "/v21.0/fb_page_flacso_id/messages"
    assert req.url.params["appsecret_proof"] == calcular_appsecret_proof("tok_fb", "sec_fb")
    assert "access_token" not in req.url.params


@pytest.mark.asyncio
async def test_enviar_respuestas_rapidas(cuenta_instagram: MetaCuenta) -> None:
    def mock_handler(request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        msg = data["message"]
        assert msg["text"] == "Elija un área:"
        assert len(msg["quick_replies"]) == 2
        assert msg["quick_replies"][0] == {
            "content_type": "text",
            "title": "Educación",
            "payload": "EDU_VALOR_COMPLETO_SIN_TRUNCAR",
        }
        assert msg["quick_replies"][1] == {
            "content_type": "text",
            "title": "Género",
            "payload": "GEN_VALOR",
        }
        return httpx.Response(200, json={"message_id": "mid.qr.1"})

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        cliente = MetaClient(cuenta=cuenta_instagram, http=mock_http)
        mensaje = MensajeRespuestasRapidas(
            texto="Elija un área:",
            opciones=(
                Opcion("Educación", "EDU_VALOR_COMPLETO_SIN_TRUNCAR"),
                Opcion("Género", "GEN_VALOR"),
            ),
        )
        res = await cliente.enviar("user_ig_1", mensaje)
        assert res.estado == "enviada"
        assert res.message_id == "mid.qr.1"


@pytest.mark.asyncio
async def test_enviar_plantilla_botones(cuenta_instagram: MetaCuenta) -> None:
    def mock_handler(request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        attachment = data["message"]["attachment"]
        assert attachment["type"] == "template"
        payload = attachment["payload"]
        assert payload["template_type"] == "button"
        assert payload["text"] == "Más información disponible:"
        assert len(payload["buttons"]) == 2
        # Botón 1: enlace
        assert payload["buttons"][0] == {
            "type": "web_url",
            "url": "https://flacso.edu.uy/medutic",
            "title": "Ver sitio web",
        }
        # Botón 2: postback
        assert payload["buttons"][1] == {
            "type": "postback",
            "title": "Pedir precios",
            "payload": "PEDIR_PRECIOS_MEDUTIC",
        }
        return httpx.Response(200, json={"message_id": "mid.btn.1"})

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        cliente = MetaClient(cuenta=cuenta_instagram, http=mock_http)
        mensaje = MensajeBotones(
            texto="Más información disponible:",
            opciones=(
                Opcion("Ver sitio web", "", url="https://flacso.edu.uy/medutic"),
                Opcion("Pedir precios", "PEDIR_PRECIOS_MEDUTIC"),
            ),
        )
        res = await cliente.enviar("user_ig_1", mensaje)
        assert res.estado == "enviada"
        assert res.message_id == "mid.btn.1"


@pytest.mark.asyncio
async def test_enviar_plantilla_lista_generica(cuenta_messenger: MetaCuenta) -> None:
    def mock_handler(request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        payload = data["message"]["attachment"]["payload"]
        assert payload["template_type"] == "generic"
        elements = payload["elements"]
        assert len(elements) == 2
        # Elemento 1 con detalle
        assert elements[0]["title"] == "Maestría en Educación"
        assert elements[0]["subtitle"] == "Inicio marzo 2027"
        assert elements[0]["buttons"] == [
            {"type": "postback", "title": "Elegir", "payload": "DETALLE_MEDU"}
        ]
        # Elemento 2 sin detalle
        assert elements[1]["title"] == "Diploma en Género"
        assert "subtitle" not in elements[1]
        assert elements[1]["buttons"] == [
            {"type": "postback", "title": "Elegir", "payload": "DETALLE_GEN"}
        ]
        return httpx.Response(200, json={"message_id": "mid.generic.1"})

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        cliente = MetaClient(cuenta=cuenta_messenger, http=mock_http)
        mensaje = MensajeLista(
            texto="Programas seleccionados:",
            elementos=(
                Opcion("Maestría en Educación", "DETALLE_MEDU", detalle="Inicio marzo 2027"),
                Opcion("Diploma en Género", "DETALLE_GEN"),
            ),
        )
        res = await cliente.enviar("user_fb_1", mensaje)
        assert res.estado == "enviada"
        assert res.message_id == "mid.generic.1"


@pytest.mark.asyncio
async def test_clasificacion_errores_4xx_rechazada(cuenta_instagram: MetaCuenta) -> None:
    # 400 Bad Request
    transport_400 = httpx.MockTransport(
        lambda _: httpx.Response(400, json={"error": {"code": 100, "error_subcode": 2018001}})
    )
    async with httpx.AsyncClient(transport=transport_400) as http_400:
        cliente = MetaClient(cuenta_instagram, http=http_400)
        res = await cliente.enviar("user_1", MensajeTexto("test"))
        assert res.estado == "rechazada"
        assert res.codigo == "http_400:2018001"

    # 429 Too Many Requests (también rechazada, no reintenta)
    transport_429 = httpx.MockTransport(lambda _: httpx.Response(429, json={"error": {"code": 4}}))
    async with httpx.AsyncClient(transport=transport_429) as http_429:
        cliente = MetaClient(cuenta_instagram, http=http_429)
        res = await cliente.enviar("user_1", MensajeTexto("test"))
        assert res.estado == "rechazada"
        assert res.codigo == "http_429:4"


@pytest.mark.asyncio
async def test_clasificacion_errores_incierta(cuenta_instagram: MetaCuenta) -> None:
    # 1. 200 sin message_id
    transport_200_sin_mid = httpx.MockTransport(lambda _: httpx.Response(200, json={"status": "ok"}))
    async with httpx.AsyncClient(transport=transport_200_sin_mid) as http_sin_mid:
        cliente = MetaClient(cuenta_instagram, http=http_sin_mid)
        res = await cliente.enviar("user_1", MensajeTexto("test"))
        assert res.estado == "incierta"
        assert res.codigo == "2xx_sin_message_id"

    # 2. 500 Internal Server Error
    transport_500 = httpx.MockTransport(lambda _: httpx.Response(500, text="Internal Error"))
    async with httpx.AsyncClient(transport=transport_500) as http_500:
        cliente = MetaClient(cuenta_instagram, http=http_500)
        res = await cliente.enviar("user_1", MensajeTexto("test"))
        assert res.estado == "incierta"
        assert res.codigo == "http_500"

    # 3. TimeoutException
    def timeout_handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timeout en Meta Graph API")

    transport_timeout = httpx.MockTransport(timeout_handler)
    async with httpx.AsyncClient(transport=transport_timeout) as http_timeout:
        cliente = MetaClient(cuenta_instagram, http=http_timeout)
        res = await cliente.enviar("user_1", MensajeTexto("test"))
        assert res.estado == "incierta"
        assert res.codigo == "timeout"

    # 4. Error de transporte / conexión
    def connect_err_handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Fallo de resolución de host")

    transport_conn = httpx.MockTransport(connect_err_handler)
    async with httpx.AsyncClient(transport=transport_conn) as http_conn:
        cliente = MetaClient(cuenta_instagram, http=http_conn)
        res = await cliente.enviar("user_1", MensajeTexto("test"))
        assert res.estado == "incierta"
        assert res.codigo == "error_transporte"


@pytest.mark.asyncio
async def test_cliente_close_preserva_http_inyectado(cuenta_instagram: MetaCuenta) -> None:
    mock_transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"message_id": "1"}))
    injected_http = httpx.AsyncClient(transport=mock_transport)

    cliente = MetaClient(cuenta_instagram, http=injected_http)
    assert cliente._propio is False
    await cliente.close()
    assert injected_http.is_closed is False

    await injected_http.aclose()
    assert injected_http.is_closed is True
