"""Caminos de `GeminiClient` y de `LLMConRespaldo` que los otros tests no recorren. Sin red."""

import httpx
import pytest
from google.genai import types

from asistente.application.llm import LLMReply, Message, ProveedorNoDisponible
from asistente.application.llm_respaldo import LLMConRespaldo
from asistente.infrastructure.gemini.client import GeminiClient


def _cliente_con(respuesta=None, error=None):
    class _Modelos:
        async def generate_content(self, **kwargs):
            if error:
                raise error
            return respuesta

    cliente = GeminiClient("clave", "modelo")
    cliente._client = type("C", (), {"aio": type("A", (), {"models": _Modelos()})()})()
    return cliente


async def test_generate_cuando_falla_la_red_lanza_proveedor_no_disponible():
    cliente = _cliente_con(error=httpx.ReadTimeout("x"))
    with pytest.raises(ProveedorNoDisponible, match="ReadTimeout"):
        await cliente.generate([Message(role="user", text="x")], "s", [])


async def test_generate_cuando_la_respuesta_trae_texto_lo_devuelve_y_descarta_el_razonamiento():
    partes = [types.Part(text="pensando", thought=True), types.Part(text="Hola")]
    respuesta = types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=partes))]
    )
    reply = await _cliente_con(respuesta).generate([Message(role="user", text="x")], "s", [])
    assert reply == LLMReply(text="Hola")


async def test_close_cierra_el_cliente_http():
    cerrado = []

    async def aclose():
        cerrado.append(True)

    cliente = GeminiClient("clave", "modelo")
    cliente._client = type("C", (), {"aio": type("A", (), {"aclose": staticmethod(aclose)})()})()
    await cliente.close()
    assert cerrado == [True]


def test_nivel_de_razonamiento_invalido_cuando_se_crea_lanza_error():
    with pytest.raises(ValueError, match="Nivel de razonamiento inválido"):
        GeminiClient("clave", "modelo", thinking_level="enorme")


class _Cerrable:
    def __init__(self, sincrono=False, falla=False):
        self.cierres = 0
        self.sincrono, self.falla = sincrono, falla

    async def generate(self, *a, **k):
        return LLMReply()

    def close(self):
        self.cierres += 1
        if self.falla:
            raise RuntimeError("secreto-123")
        if self.sincrono:
            return None

        async def _a():
            return None

        return _a()


class _SinCierre:
    async def generate(self, *a, **k):
        return LLMReply()


class _ConAclose(_SinCierre):
    cierres = 0

    async def aclose(self):
        type(self).cierres += 1


async def test_close_cuando_el_mismo_cliente_es_principal_y_respaldo_lo_cierra_una_vez():
    uno = _Cerrable()
    await LLMConRespaldo(uno, uno).close()
    assert uno.cierres == 1


async def test_close_cuando_un_cliente_no_se_puede_cerrar_lo_saltea():
    cerrable = _Cerrable(sincrono=True)
    await LLMConRespaldo(_SinCierre(), cerrable).close()
    assert cerrable.cierres == 1


async def test_close_cuando_el_cliente_solo_tiene_aclose_lo_usa():
    await LLMConRespaldo(_ConAclose(), _SinCierre()).close()
    assert _ConAclose.cierres == 1


async def test_close_cuando_un_cliente_falla_sigue_con_el_otro_y_no_filtra_el_mensaje(caplog):
    malo, bueno = _Cerrable(falla=True), _Cerrable()
    await LLMConRespaldo(malo, bueno).close()
    assert bueno.cierres == 1
    assert "secreto-123" not in caplog.text
    assert "RuntimeError" in caplog.text


async def test_generate_con_historial_de_herramientas_traduce_llamadas_resultados_y_firma():
    from asistente.application.llm import ToolCall, ToolResult

    vistos = []

    class _Modelos:
        async def generate_content(self, *, model, contents, config):
            vistos.extend(contents)
            partes = [types.Part(function_call=types.FunctionCall(name="f", args={"a": 1}, id="9"),
                                 thought_signature=b"sig")]
            return types.GenerateContentResponse(
                candidates=[types.Candidate(content=types.Content(role="model", parts=partes))]
            )

    cliente = GeminiClient("clave", "modelo")
    cliente._client = type("C", (), {"aio": type("A", (), {"models": _Modelos()})()})()
    historial = [
        Message(role="user", text="hola"),
        Message(role="assistant", text="ok", tool_calls=(ToolCall("f", {"a": 1}, "9", {"thought_signature": "c2ln"}),)),
        Message(role="tool", tool_results=(ToolResult("f", {"n": 1}, "9"),)),
    ]
    reply = await cliente.generate(historial, "s", [])

    assert [c.role for c in vistos] == ["user", "model", "user"]
    assert vistos[1].parts[1].thought_signature == b"sig"
    assert vistos[2].parts[0].function_response.name == "f"
    assert reply.tool_calls[0].name == "f"
    assert reply.tool_calls[0].extra == {"thought_signature": "c2ln"}


async def test_generate_cuando_la_llamada_no_trae_firma_no_la_agrega():
    partes = [types.Part(function_call=types.FunctionCall(name="f", args=None))]
    respuesta = types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=partes))]
    )
    reply = await _cliente_con(respuesta).generate([Message(role="user", text="x")], "s", [])
    assert reply.tool_calls[0].extra == {}
    assert reply.tool_calls[0].args == {}


async def test_generate_cuando_no_hay_candidatos_o_contenido_devuelve_respuesta_vacia(caplog):
    sin_candidatos = types.GenerateContentResponse(candidates=[])
    sin_contenido = types.GenerateContentResponse(candidates=[types.Candidate(finish_reason="SAFETY")])
    for respuesta in (sin_candidatos, sin_contenido):
        assert await _cliente_con(respuesta).generate([Message(role="user", text="x")], "s", []) == LLMReply()
    assert "sin candidatos" in caplog.text
    assert "SAFETY" in caplog.text


def test_to_content_cuando_el_mensaje_solo_trae_una_llamada_no_agrega_parte_de_texto():
    from asistente.application.llm import ToolCall
    from asistente.infrastructure.gemini.client import _to_content

    contenido = _to_content(Message(role="assistant", tool_calls=(ToolCall("f", {}, "1"),)))
    assert len(contenido.parts) == 1
    assert contenido.parts[0].thought_signature is None
