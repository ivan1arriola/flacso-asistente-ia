"""La IA redacta la ficha como respuesta a la pregunta; si algo falla, se envía la vista del catálogo."""

import asyncio
from datetime import date

from asistente.application.guardrails import Limits
from asistente.application.llm import LLMReply, ProveedorNoDisponible
from asistente.application.prompts import CONTEXTO_FUENTE, REDACTOR_PROMPT
from asistente.application.redactor import Redactor
from helpers import (
    RepoProgramas,
    ScriptLLM,
    armar,
    elegir,
    es_redaccion,
    mensaje,
    oferta,
    prehecha,
    redactar,
    resumen,
)

REQUISITOS = "Título universitario y carta de motivación."
PREGUNTA = "¿qué piden para entrar al diploma en género?"


def _repo() -> RepoProgramas:
    return RepoProgramas(
        [resumen(1, "Diploma en Género", "diploma")],
        ofertas=[oferta(1, "Diploma en Género", "diploma", requisitos_ingreso=REQUISITOS)],
    )


def _ficha():
    return elegir("ficha_programa", programa="Diploma en Género", aspecto="requisitos")


async def _vista():
    """Lo que se responde hoy, sin redacción."""
    agente, _, _ = armar(ScriptLLM(_ficha()), _repo())
    return await agente.responder(mensaje(PREGUNTA))


async def _con_redaccion(*guion, plazo: float = 20.0, limits: Limits | None = None):
    llm = ScriptLLM(*guion)
    agente, _, _ = armar(llm, _repo(), redactor=Redactor(llm, plazo_segundos=plazo), limits=limits)
    return await agente.responder(mensaje(PREGUNTA)), llm


async def test_la_ia_responde_la_pregunta_con_los_datos_de_la_ficha():
    texto = "Para el Diploma en Género se pide título universitario y una carta de motivación."
    respuesta, llm = await _con_redaccion(_ficha(), redactar(texto))
    vista = await _vista()

    assert respuesta.texto == texto
    assert respuesta.opciones == vista.opciones  # las opciones las sigue armando el código
    assert [tipo for tipo, _, _ in llm.llamadas] == ["elegir", "redactar"]
    _, prompt, historial = llm.llamadas[1]
    # El prompt suma lo que trae la fuente; el mensaje, los datos y los botones que verá debajo.
    assert prompt.startswith(REDACTOR_PROMPT) and CONTEXTO_FUENTE["ficha_programa"] in prompt
    assert PREGUNTA in historial[0].text and REQUISITOS in historial[0].text
    assert all(f"«{o.titulo}»" in historial[0].text for o in vista.opciones)


async def test_una_fuente_sin_contexto_usa_el_prompt_base():
    llm = ScriptLLM(redactar("Texto."))
    await Redactor(llm).redactar("¿x?", "Texto.", date(2026, 12, 10), fuente="otra")
    _, prompt, historial = llm.llamadas[0]
    assert prompt == REDACTOR_PROMPT
    assert "Botones debajo de su respuesta: ninguno." in historial[0].text


async def test_si_la_redaccion_inventa_un_enlace_se_envia_la_vista():
    respuesta, _ = await _con_redaccion(_ficha(), redactar("Inscríbase en https://falso.example/"))
    assert respuesta.texto == (await _vista()).texto


async def test_si_el_proveedor_falla_al_redactar_se_envia_la_vista():
    respuesta, _ = await _con_redaccion(_ficha(), ProveedorNoDisponible("Gemini 503"))
    assert respuesta.texto == (await _vista()).texto


async def test_si_la_redaccion_no_llega_a_tiempo_se_envia_la_vista():
    class Lento(ScriptLLM):
        async def generate(self, history, system_prompt, tools, forzar_herramienta=None, obligar_herramienta=False):
            if es_redaccion(tools):
                await asyncio.sleep(1)
            return await super().generate(history, system_prompt, tools, forzar_herramienta, obligar_herramienta)

    llm = Lento(_ficha(), redactar("no debería llegar"))
    agente, _, _ = armar(llm, _repo(), redactor=Redactor(llm, plazo_segundos=0.01))
    respuesta = await agente.responder(mensaje(PREGUNTA))
    assert respuesta.texto == (await _vista()).texto


async def test_si_el_modelo_no_elige_ninguna_herramienta_se_envia_la_vista():
    class SinRespuesta(ScriptLLM):
        async def generate(self, history, system_prompt, tools, forzar_herramienta=None, obligar_herramienta=False):
            if es_redaccion(tools):
                return LLMReply()
            return await super().generate(history, system_prompt, tools, forzar_herramienta, obligar_herramienta)

    llm = SinRespuesta(_ficha())
    agente, _, _ = armar(llm, _repo(), redactor=Redactor(llm))
    respuesta = await agente.responder(mensaje(PREGUNTA))
    assert respuesta.texto == (await _vista()).texto


async def test_sin_cupo_de_llamadas_no_se_redacta():
    # Una sola llamada por ventana: la usa el selector.
    limits = Limits(max_llamadas_ia_globales_por_ventana=1, ventana_frecuencia_segundos=60)
    respuesta, llm = await _con_redaccion(_ficha(), limits=limits)
    assert respuesta.texto == (await _vista()).texto
    assert llm.cantidad == 1


async def test_las_respuestas_que_no_son_consultas_no_se_redactan():
    respuesta, llm = await _con_redaccion(elegir("fuera_de_alcance"))
    assert llm.cantidad == 1
    assert respuesta.texto


async def test_sin_redactor_el_turno_es_el_de_siempre():
    llm = ScriptLLM(_ficha())
    agente, _, _ = armar(llm, _repo())
    await agente.responder(mensaje(PREGUNTA))
    assert llm.cantidad == 1


async def test_si_la_prehecha_alcanza_se_envia_tal_cual():
    respuesta, llm = await _con_redaccion(_ficha(), prehecha())
    vista = await _vista()
    assert (respuesta.texto, respuesta.opciones) == (vista.texto, vista.opciones)
    assert [tipo for tipo, _, _ in llm.llamadas] == ["elegir", "redactar"]


async def test_una_ficha_que_termina_en_lista_para_elegir_no_se_redacta():
    repo = RepoProgramas([resumen(1, "Diploma en Género", "diploma"), resumen(2, "Maestría en Género", "maestria")])
    # Si se llamara al redactor, consumiría el segundo paso y habría dos llamadas.
    llm = ScriptLLM(elegir("ficha_programa", programa="Género"), redactar("no debería usarse"))
    agente, _, _ = armar(llm, repo, redactor=Redactor(llm))
    respuesta = await agente.responder(mensaje("¿qué tienen de género?"))
    assert llm.cantidad == 1
    assert respuesta.opciones  # la lista para elegir
