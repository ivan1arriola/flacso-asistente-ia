"""El registro de la consulta en el puente del plugin: qué se envía y cómo se interpreta la respuesta."""

import json

import httpx
import pytest

from asistente.domain.consulta_informacion import ConsultaInformacion, DatosContacto, NivelAcademico
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.atribucion import contexto_origen
from asistente.infrastructure.wordpress.consultas import WordPressRegistroConsultas

TOKEN = "t" * 40


def _consulta(categoria=Categoria.OFERTA) -> ConsultaInformacion:
    datos = DatosContacto("Lucía", "Pérez", "l@e.org", "Chile", "Psicóloga", NivelAcademico.UNIVERSITARIO)
    return ConsultaInformacion("metabot-" + "a" * 64, "conv-opaca", Foco(categoria, 17, "Maestría"), datos, "msg")


def _registro(handler) -> WordPressRegistroConsultas:
    http = httpx.AsyncClient(base_url="https://x.test", transport=httpx.MockTransport(handler))
    return WordPressRegistroConsultas("https://x.test", TOKEN, http)


async def test_envia_el_payload_del_puente_con_el_token():
    vistos = []

    def handler(request: httpx.Request) -> httpx.Response:
        vistos.append(request)
        return httpx.Response(200, json={"ok": True, "consultaId": "c1", "duplicate": False})

    with contexto_origen("instagram"):
        assert (await _registro(handler).registrar(_consulta())).estado == "registrada"
    request = vistos[0]
    assert request.url.path == "/wp-json/flacso/v1/chatbot/consultas"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    cuerpo = json.loads(request.content)
    assert cuerpo["academic"] == {"kind": "offer", "id": 17} and cuerpo["channel"] == "instagram"
    assert cuerpo["country"] == "Chile" and cuerpo["profession"] == "Psicóloga"
    assert cuerpo["educationLevel"] == "Título universitario"  # el texto exacto que valida el plugin
    assert cuerpo["marketingConsentGranted"] is True  # el resumen de una oferta muestra el aviso


async def test_un_seminario_se_envia_como_seminar_sin_consentimiento():
    def handler(request: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(request.content)
        assert cuerpo["academic"]["kind"] == "seminar"
        assert "marketingConsentGranted" not in cuerpo  # los seminarios no tienen aviso ni campaña
        return httpx.Response(200, json={"ok": True})

    await _registro(handler).registrar(_consulta(Categoria.SEMINARIO))


@pytest.mark.parametrize(
    ("respuesta", "esperado"),
    [
        (httpx.Response(200, json={"ok": True, "duplicate": True}), "duplicada"),
        (httpx.Response(422, json={"ok": False, "code": "invalid_fields"}), "rechazada"),
        (httpx.Response(503, json={"ok": False}), "no_disponible"),
        (httpx.Response(200, text="<html>"), "no_disponible"),
    ],
)
async def test_traduce_la_respuesta_del_sitio(respuesta, esperado):
    assert (await _registro(lambda request: respuesta).registrar(_consulta())).estado == esperado


async def test_sin_conexion_no_lanza():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("caído")

    assert (await _registro(handler).registrar(_consulta())).estado == "no_disponible"


def test_un_token_corto_se_rechaza():
    with pytest.raises(ValueError):
        WordPressRegistroConsultas("https://x.test", "corto")
