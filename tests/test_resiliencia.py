"""Filtro de mensajes triviales y cliente con respaldo, sin red."""

import pytest
from google.genai import errors

from asistente.application.heuristicas import es_trivial
from asistente.application.intenciones import ClasificadorIntencion
from asistente.application.llm import LLMReply, Message, ProveedorNoDisponible
from asistente.application.llm_respaldo import LLMConRespaldo
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.intenciones import Intencion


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


class _LLM:
    def __init__(self, *resultados) -> None:
        self._resultados = list(resultados)
        self.llamadas = 0

    async def generate(self, history, system_prompt, tools, forzar_herramienta=None):
        self.llamadas += 1
        resultado = self._resultados.pop(0)
        if isinstance(resultado, Exception):
            raise resultado
        return resultado


async def test_el_saludo_no_consulta_al_modelo():
    llm = _LLM()
    intencion = await ClasificadorIntencion(llm).clasificar(
        [Message(role="user", text="Hola, buen día")], EstadoConversacion()
    )
    assert intencion is Intencion.SALUDO
    assert llm.llamadas == 0


async def test_una_consulta_real_si_consulta_al_modelo():
    from asistente.application.llm import ToolCall

    llm = _LLM(LLMReply(tool_calls=(ToolCall("clasificar_intencion", {"intencion": "eventos"}),)))
    intencion = await ClasificadorIntencion(llm).clasificar(
        [Message(role="user", text="hola, qué charlas hay?")], EstadoConversacion()
    )
    assert intencion is Intencion.EVENTOS
    assert llm.llamadas == 1


async def _generar(cliente: LLMConRespaldo) -> LLMReply:
    return await cliente.generate([Message(role="user", text="x")], "s", [])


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
    cliente = LLMConRespaldo(
        _LLM(ProveedorNoDisponible("a")), _LLM(ProveedorNoDisponible("b"))
    )
    with pytest.raises(ProveedorNoDisponible):
        await _generar(cliente)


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

    for codigo, esperado in ((429, ProveedorNoDisponible), (503, ProveedorNoDisponible),
                             (400, errors.ClientError)):
        aio = _Aio()
        aio.models = _Modelos(
            (errors.ClientError if codigo < 500 else errors.ServerError)(codigo, {"error": {}})
        )
        cliente._client = type("C", (), {"aio": aio})()
        with pytest.raises(esperado):
            await cliente.generate([Message(role="user", text="x")], "s", [])
