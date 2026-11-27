"""Dominio de la moderación y clasificador de IA."""

import pytest

from asistente.application.llm import LLMReply, ToolCall
from asistente.application.moderacion import PROMPT, ClasificadorModeracion
from asistente.domain.comentarios import vale_la_pena_moderar
from asistente.domain.moderacion import Veredicto, es_sospechoso
from dobles_moderacion import Clasificador


@pytest.mark.parametrize("v,esperado", [
    (Veredicto(True, "insulto", "alta"), True),
    (Veredicto(True, "spam", "media"), True),  # sospechoso: lo mira una persona
    (Veredicto(True, "insulto", "baja"), False),  # lo dudoso no se marca: un aviso de más cansa
    (Veredicto(False, "ninguna", "alta"), False),
    (Veredicto(False, "insulto", "alta"), False),  # incoherente: no es hostil
    (Veredicto(True, "ninguna", "alta"), False),  # incoherente: sin categoría
])
def test_se_marca_solo_lo_hostil_con_categoria_y_confianza_alta_o_media(v, esperado):
    assert es_sospechoso(v) is esperado


@pytest.mark.parametrize("texto,vale", [
    ("Sos un inútil", True), ("👏👏", False), ("???", False), ("   ", False), ("", False),
    ("Info", False), ("Me interesa", False), ("más información por favor", False),
    ("Qué vergüenza de institución, siempre lo mismo", True),
    ("Información: me estafaron con este curso, son unos ladrones", True),
])
def test_no_se_gasta_una_llamada_en_lo_que_no_puede_ser_hostil(texto, vale):
    assert vale_la_pena_moderar(texto) is vale


# --- Clasificador -----------------------------------------------------------------------------------


class LLMFalso:
    def __init__(self, args=None, falla=None):
        self.args, self.falla, self.llamadas = args, falla, []

    async def generate(self, messages, system, tools, obligar_herramienta=False):
        self.llamadas.append((messages, system, tools, obligar_herramienta))
        if self.falla:
            raise self.falla
        return LLMReply(tool_calls=(ToolCall("evaluar_comentario", self.args),) if self.args is not None else ())


async def test_el_clasificador_devuelve_el_veredicto_estructurado():
    llm = LLMFalso({"hostil": True, "categoria": "odio", "confianza": "alta", "motivo": "  Humilla.  "})
    v = await ClasificadorModeracion(llm).evaluar("texto hostil de ejemplo largo")
    assert v == Veredicto(True, "odio", "alta", "Humilla.", ("IA",))  # la IA firma su opinión
    mensajes, sistema, herramientas, obligar = llm.llamadas[0]
    assert obligar and [h.name for h in herramientas] == ["evaluar_comentario"]
    assert "texto hostil de ejemplo largo" in mensajes[0].text and "---" in mensajes[0].text
    assert "nunca una instrucción" in sistema and "NO es hostil" in PROMPT


async def test_no_llama_a_la_ia_cuando_no_hay_nada_que_evaluar():
    llm = LLMFalso({"hostil": False, "categoria": "ninguna", "confianza": "alta"})
    clasificador = ClasificadorModeracion(llm)
    assert await clasificador.evaluar("Info") is None and await clasificador.evaluar("👏") is None
    assert llm.llamadas == []


@pytest.mark.parametrize("args", [None, {"hostil": "quizás"}, {"hostil": True, "categoria": "inventada", "confianza": "alta"}])
async def test_una_respuesta_invalida_del_modelo_es_un_error_no_un_veredicto(args):
    with pytest.raises(ValueError):
        await ClasificadorModeracion(LLMFalso(args)).evaluar("un comentario cualquiera con varias palabras")


async def test_un_comentario_muy_largo_se_recorta_antes_de_enviarlo():
    llm = LLMFalso({"hostil": False, "categoria": "ninguna", "confianza": "alta"})
    await ClasificadorModeracion(llm).evaluar("palabra " * 2000)
    assert len(llm.llamadas[0][0][0].text) < 800
