"""Filtro de saludos, modelo de respaldo y traducción de errores de Gemini. Sin red."""

import pytest
from google.genai import errors

from asistente.application.heuristicas import es_trivial, tipo_trivial
from asistente.application.llm import LLMReply, Message, ProveedorNoDisponible
from asistente.application.llm_respaldo import LLMConRespaldo


@pytest.mark.parametrize(
    "texto",
    ["hola", "Hola!!", "¡Buen día!", "buenas tardes", "hola, ¿qué tal?", "muchas gracias",
     "Gracias :)", "chau", "hasta luego", "muchísimas gracias, equipo"],
)
def test_mensajes_triviales(texto):
    assert es_trivial(texto)


@pytest.mark.parametrize(
    "texto",
    ["", "dale", "ok", "sí", "hola, cuánto sale la maestría", "gracias, y los costos?",
     "buenas, quiero info del diploma en género", "que", "como"],
)
def test_lo_que_no_es_trivial_va_al_modelo(texto):
    assert not es_trivial(texto)


@pytest.mark.parametrize(
    ("texto", "tipo"),
    [("hola", "saludo"), ("buen día", "saludo"), ("muchas gracias", "agradecimiento"),
     ("gracias, hasta luego", "agradecimiento"), ("chau", "despedida"), ("hasta luego", "despedida")],
)
def test_clase_de_mensaje_trivial(texto, tipo):
    assert tipo_trivial(texto) == tipo


class _LLM:
    def __init__(self, *resultados) -> None:
        self._resultados = list(resultados)
        self.llamadas = 0

    async def generate(self, history, system_prompt, tools, forzar_herramienta=None, obligar_herramienta=False):
        self.llamadas += 1
        resultado = self._resultados.pop(0)
        if isinstance(resultado, Exception):
            raise resultado
        return resultado


async def _generar(cliente: LLMConRespaldo) -> LLMReply:
    return await cliente.generate([Message(role="user", text="x")], "s", [], obligar_herramienta=True)


async def test_si_el_principal_cae_responde_el_respaldo():
    principal = _LLM(ProveedorNoDisponible("Gemini 429"))
    respaldo = _LLM(LLMReply(text="desde el respaldo"))
    assert (await _generar(LLMConRespaldo(principal, respaldo))).text == "desde el respaldo"


async def test_un_error_que_no_es_transitorio_no_conmuta():
    principal = _LLM(ValueError("pedido inválido"))
    respaldo = _LLM()
    with pytest.raises(ValueError):
        await _generar(LLMConRespaldo(principal, respaldo))
    assert respaldo.llamadas == 0


async def test_el_principal_descansa_y_vuelve_pasado_el_enfriamiento():
    ahora = [0.0]
    principal = _LLM(ProveedorNoDisponible("429"), LLMReply(text="principal"))
    respaldo = _LLM(LLMReply(text="r1"), LLMReply(text="r2"))
    cliente = LLMConRespaldo(principal, respaldo, enfriamiento=60, reloj=lambda: ahora[0])

    assert (await _generar(cliente)).text == "r1"  # falla y conmuta
    ahora[0] = 30
    assert (await _generar(cliente)).text == "r2"  # sigue descansando
    assert principal.llamadas == 1
    ahora[0] = 61
    assert (await _generar(cliente)).text == "principal"  # vuelve


async def test_si_fallan_los_dos_se_propaga_el_error():
    cliente = LLMConRespaldo(_LLM(ProveedorNoDisponible("a")), _LLM(ProveedorNoDisponible("b")))
    with pytest.raises(ProveedorNoDisponible):
        await _generar(cliente)


async def test_el_respaldo_recibe_la_misma_exigencia_de_elegir_una_funcion():
    visto = {}

    class Espia(_LLM):
        async def generate(self, history, system_prompt, tools, forzar_herramienta=None, obligar_herramienta=False):
            visto["obligar"] = obligar_herramienta
            return LLMReply()

    cliente = LLMConRespaldo(_LLM(ProveedorNoDisponible("429")), Espia())
    await _generar(cliente)
    assert visto["obligar"] is True


async def test_gemini_traduce_solo_los_errores_transitorios():
    from asistente.infrastructure.gemini.client import GeminiClient

    class _Modelos:
        def __init__(self, error):
            self.error = error

        async def generate_content(self, **kwargs):
            raise self.error

    cliente = GeminiClient("clave", "modelo")

    class _Aio:
        pass

    for codigo, esperado in ((429, ProveedorNoDisponible), (503, ProveedorNoDisponible), (400, errors.ClientError)):
        aio = _Aio()
        aio.models = _Modelos((errors.ClientError if codigo < 500 else errors.ServerError)(codigo, {"error": {}}))
        cliente._client = type("C", (), {"aio": aio})()
        with pytest.raises(esperado):
            await cliente.generate([Message(role="user", text="x")], "s", [])


async def test_lo_que_se_le_pide_a_gemini_segun_el_modo():
    """Sin exigencia no fuerza nada; `forzar` nombra una función; `obligar` deja elegir cualquiera."""
    from google.genai import types

    from asistente.application.llm import ToolSpec
    from asistente.infrastructure.gemini.client import GeminiClient

    vistos = []

    class _Modelos:
        async def generate_content(self, *, model, contents, config):
            assert config.max_output_tokens == 1024
            vistos.append(config.tool_config)
            return types.GenerateContentResponse(candidates=[])

    cliente = GeminiClient("clave", "modelo")
    cliente._client = type("C", (), {"aio": type("A", (), {"models": _Modelos()})()})()
    herramientas = [ToolSpec("a", "x", {"type": "object", "properties": {}})]
    historial = [Message(role="user", text="x")]

    await cliente.generate(historial, "s", herramientas)
    await cliente.generate(historial, "s", herramientas, forzar_herramienta="a")
    await cliente.generate(historial, "s", herramientas, obligar_herramienta=True)

    libre, forzada, obligada = vistos
    assert libre is None
    assert forzada.function_calling_config.mode == types.FunctionCallingConfigMode.ANY
    assert forzada.function_calling_config.allowed_function_names == ["a"]
    assert obligada.function_calling_config.mode == types.FunctionCallingConfigMode.ANY
    assert obligada.function_calling_config.allowed_function_names is None
