"""El selector: qué le muestra al modelo y qué respuesta del catálogo devuelve."""

from datetime import date

from helpers import RegistroFalso, RepoEventos, RepoInstitucional, RepoProgramas, ScriptLLM, elegir
from asistente.application.llm import Message
from asistente.application.selector import Selector
from asistente.container import ensamblar_catalogo
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Foco

HOY = date(2026, 11, 1)


def _selector(llm):
    catalogo, _ = ensamblar_catalogo(
        RepoProgramas(), RepoEventos(), RepoInstitucional(), llm, RegistroFalso(),
        hoy=lambda: HOY, ahora=lambda: None, correo="",
    )
    return Selector(llm, catalogo)


async def test_elegir_sin_historial_no_consulta_al_modelo_y_devuelve_none():
    llm = ScriptLLM()
    assert await _selector(llm).elegir([], EstadoConversacion(), HOY) is None
    assert llm.cantidad == 0


async def test_elegir_cuando_el_ultimo_turno_no_es_del_usuario_devuelve_none():
    llm = ScriptLLM()
    historial = [Message("user", "hola"), Message("assistant", "Buen día")]
    assert await _selector(llm).elegir(historial, EstadoConversacion(), HOY) is None
    assert llm.cantidad == 0


async def test_elegir_descarta_los_turnos_iniciales_que_no_son_del_usuario():
    llm = ScriptLLM(elegir("saludo", tipo="saludo"))
    historial = [Message("assistant", "Buen día"), Message("user", "hola")]
    await _selector(llm).elegir(historial, EstadoConversacion(), HOY)
    _, _, enviados = llm.llamadas[0]
    assert [m.role for m in enviados] == ["user"]


async def test_elegir_agrega_la_fecha_y_el_programa_en_foco_al_ultimo_mensaje():
    llm = ScriptLLM(elegir("saludo", tipo="saludo"))
    foco = Foco(Categoria.OFERTA, 1, "Maestría X", "", True)
    await _selector(llm).elegir([Message("user", "hola")], EstadoConversacion(foco=foco), HOY)
    texto = llm.llamadas[0][2][-1].text
    assert texto == (
        "hola\n\nContexto de la conversación:\nHoy es 2026-11-01.\nPrograma en foco: «Maestría X» (oferta)."
    )


async def test_elegir_devuelve_la_respuesta_del_catalogo_con_sus_parametros():
    llm = ScriptLLM(elegir("buscar_programas", consulta="género"))
    r = await _selector(llm).elegir([Message("user", "algo de género")], EstadoConversacion(), HOY)
    assert r == ("buscar_programas", {"consulta": "género"})


async def test_elegir_cuando_el_modelo_pide_una_respuesta_que_la_ia_no_puede_elegir_devuelve_none():
    llm = ScriptLLM(elegir("elegir_programa", programas=["a", "b"]))
    assert await _selector(llm).elegir([Message("user", "hola")], EstadoConversacion(), HOY) is None
