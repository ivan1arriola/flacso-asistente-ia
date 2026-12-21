"""El aviso de límite sale una sola vez por ráfaga: si no, otro bot que contesta cada aviso arma un bucle."""

from test_agent_caminos import DIPLOMAS, _Cola, _guardar, _pedido
from helpers import ScriptLLM, armar, mensaje

from asistente.application.guardrails import Admision, LimitadorFrecuencia, Limits
from asistente.application.respuestas import vistas
from asistente.domain.conversacion import EstadoConversacion


def test_el_limitador_distingue_admitido_primer_rechazo_y_rechazo_repetido():
    reloj = [0.0]
    lim = LimitadorFrecuencia(Limits(ventana_frecuencia_segundos=10.0, max_mensajes_por_ventana=1), lambda: reloj[0])
    assert lim.admitir_mensaje("k") is Admision.ADMITIDO
    assert lim.admitir_mensaje("k") is Admision.PRIMER_RECHAZO
    assert lim.admitir_mensaje("k") is Admision.RECHAZO_REPETIDO
    assert lim.admitir_mensaje("otra") is Admision.ADMITIDO
    reloj[0] = 11.0  # vuelve la cuota: la próxima ráfaga vuelve a avisar una vez
    assert lim.admitir_mensaje("k") is Admision.ADMITIDO
    assert lim.admitir_mensaje("k") is Admision.PRIMER_RECHAZO


def test_un_aviso_viejo_no_cuenta_como_ya_avisado_y_el_registro_esta_acotado():
    reloj = [0.0]
    lim = LimitadorFrecuencia(Limits(ventana_frecuencia_segundos=10.0, max_mensajes_por_ventana=1), lambda: reloj[0])
    assert lim.rechazar("k") is Admision.PRIMER_RECHAZO
    reloj[0] = 11.0
    assert lim.rechazar("k") is Admision.PRIMER_RECHAZO
    for i in range(300):
        lim.rechazar(f"s{i}")
    reloj[0] = 30.0
    lim.rechazar("nueva")
    assert len(lim._avisadas) < 10


async def test_superado_el_limite_solo_el_primer_rechazo_lleva_aviso_y_los_demas_no_llaman_a_la_ia():
    llm = ScriptLLM()
    agente, _, _ = armar(llm, DIPLOMAS, limits=Limits(max_mensajes_por_ventana=1), reloj=lambda: 0.0)
    await agente.responder(mensaje("hola"))
    entregas = []

    async def preparar(respuesta, sesion):
        entregas.append((respuesta.texto, sesion))

    for _ in range(4):
        await agente.responder(mensaje("qué diplomas tienen"), preparar=preparar)
    assert entregas == [(vistas.TEXTO_LIMITE_FRECUENCIA, None), ("", None), ("", None), ("", None)]
    assert llm.cantidad == 0


async def test_demasiados_turnos_en_espera_avisan_una_vez_y_despues_callan():
    agente, _, _ = armar(ScriptLLM(), DIPLOMAS)
    agente._locks = _Cola(en_espera=99)
    textos = [(await agente.responder(mensaje("hola"))).texto for _ in range(3)]
    assert textos == [vistas.TEXTO_LIMITE_FRECUENCIA, "", ""]


async def test_agotado_el_tope_global_de_ia_avisa_una_vez_y_despues_calla():
    agente, store, _ = armar(
        ScriptLLM(), DIPLOMAS, limits=Limits(max_llamadas_ia_globales_por_ventana=1), reloj=lambda: 0.0
    )
    agente._limitador.admitir_llamada_ia()
    textos = [(await agente.responder(mensaje("qué diplomas tienen"))).texto for _ in range(3)]
    assert textos == [vistas.texto_limite_frecuencia(False), "", ""]
    # Con un pedido abierto pasa lo mismo por el otro camino.
    await _guardar(store, estado=EstadoConversacion(informacion=_pedido()))
    otros = [(await agente.responder(mensaje("mi nombre es Ana", usuario="u2"))).texto for _ in range(2)]
    assert otros[1] == ""
