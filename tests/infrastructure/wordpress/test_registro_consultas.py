"""El registro de la consulta en el puente del plugin: qué se envía y cómo se interpreta la respuesta."""

import json

import httpx
import pytest

from asistente.domain.consulta_informacion import ConsultaInformacion, DatosContacto, NivelAcademico
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.atribucion import contexto_origen
from asistente.infrastructure.wordpress.consultas import (
    SimuladorRegistroConsultas,
    WordPressRegistroConsultas,
)

TOKEN = "t" * 40


def _consulta(categoria=Categoria.OFERTA) -> ConsultaInformacion:
    datos = DatosContacto("Lucía", "Pérez", "l@e.org", "Chile", "Psicóloga", NivelAcademico.UNIVERSITARIO)
    return ConsultaInformacion("metabot-" + "a" * 64, "conv-opaca", Foco(categoria, 17, "Maestría"), datos, "msg")


def _registro(handler) -> WordPressRegistroConsultas:
    http = httpx.AsyncClient(base_url="https://x.test", transport=httpx.MockTransport(handler))
    return WordPressRegistroConsultas("https://x.test", TOKEN, http)


async def test_registrar_cuando_es_una_oferta_envia_el_payload_del_puente_con_el_token():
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


async def test_registrar_cuando_es_un_seminario_se_envia_como_seminar_sin_consentimiento():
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
        (httpx.Response(400, json={"ok": False}), "rechazada"),
        (httpx.Response(503, json={"ok": False}), "no_disponible"),
        (httpx.Response(200, text="<html>"), "no_disponible"),
        (httpx.Response(200, json=["no", "es", "un", "objeto"]), "no_disponible"),
    ],
)
async def test_registrar_cuando_el_sitio_responde_traduce_la_respuesta(respuesta, esperado):
    assert (await _registro(lambda request: respuesta).registrar(_consulta())).estado == esperado


async def test_registrar_cuando_no_hay_conexion_no_lanza_y_queda_no_disponible():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("caído")

    assert (await _registro(handler).registrar(_consulta())).estado == "no_disponible"


async def test_registrar_cuando_el_sitio_da_timeout_queda_no_disponible():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lento")

    assert (await _registro(handler).registrar(_consulta())).estado == "no_disponible"


def test_crear_cuando_el_token_es_corto_se_rechaza():
    with pytest.raises(ValueError):
        WordPressRegistroConsultas("https://x.test", "corto")


async def test_close_cierra_el_cliente_http():
    registro = _registro(lambda request: httpx.Response(200))
    await registro.close()
    assert registro._http.is_closed


async def test_simulador_en_modo_prueba_guarda_a_lo_sumo_50_y_no_envia_nada():
    simulador = SimuladorRegistroConsultas()
    for _ in range(55):
        assert (await simulador.registrar(_consulta())).estado == "simulada"
    assert len(simulador.simuladas) == 50
    await simulador.close()


def test_build_registro_sin_token_es_modo_prueba_y_con_token_es_el_real():
    from asistente.config import Settings
    from asistente.container import build_registro

    assert isinstance(build_registro(Settings(_env_file=None, flacso_inquiries_token="")), SimuladorRegistroConsultas)
    real = build_registro(Settings(_env_file=None, flacso_inquiries_token=TOKEN))
    assert isinstance(real, WordPressRegistroConsultas)
