"""Caminos del agente que no recorren los tests del turno normal: límites, pedidos, referencias."""

from contextlib import asynccontextmanager

from helpers import RepoProgramas, ScriptLLM, armar, elegir, interpretar, mensaje, resumen, sesion_de

from asistente.application.guardrails import Limits
from asistente.application.llm import Message
from asistente.application.messages import IncomingMessage
from asistente.application.ports import Sesion
from asistente.application.proceso_informacion import TEXTO_CANCELADO
from asistente.application.respuesta import Opcion, Respuesta
from asistente.application.respuestas import vistas
from asistente.domain.consulta_informacion import DatosContacto, EtapaInformacion, ProcesoInformacion
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Foco

DIPLOMAS = RepoProgramas([resumen(1, "Diploma en Género", "diploma"), resumen(2, "Diploma en Infancias", "diploma")])
FOCO_A = Foco(Categoria.OFERTA, 1, "Diploma en Género", "", True)
FOCO_B = Foco(Categoria.OFERTA, 2, "Diploma en Infancias", "", True)


def _pedido(programa=FOCO_A, etapa=EtapaInformacion.RECOPILANDO):
    return ProcesoInformacion(etapa, DatosContacto(), programa)


async def _guardar(store, **campos):
    await store.save("consola:u1", Sesion(**campos))


class _Cola:
    """Un bloqueo que simula tener turnos esperando: el agente nunca llega a adquirirlo."""

    def __init__(self, en_espera):
        self._en_espera = en_espera

    def en_espera(self, key):
        return self._en_espera

    @asynccontextmanager
    async def acquire(self, key):
        raise AssertionError("no debería adquirir el bloqueo")
        yield


async def test_responder_cuando_hay_demasiados_turnos_esperando_responde_el_limite_sin_gastar_ia():
    llm = ScriptLLM()
    agente, _, _ = armar(llm, DIPLOMAS)
    agente._locks = _Cola(en_espera=99)
    r = await agente.responder(mensaje("hola"))
    assert r.texto == vistas.TEXTO_LIMITE_FRECUENCIA
    assert llm.cantidad == 0


async def test_responder_cuando_hay_demasiados_turnos_esperando_avisa_al_adaptador_sin_sesion():
    agente, _, _ = armar(ScriptLLM(), DIPLOMAS)
    agente._locks = _Cola(en_espera=99)
    llamadas = []

    async def preparar(respuesta, sesion):
        llamadas.append((respuesta.texto, sesion))

    await agente.responder(mensaje("hola"), preparar=preparar)
    assert llamadas == [(vistas.TEXTO_LIMITE_FRECUENCIA, None)]


async def test_responder_con_el_tope_de_espera_en_cero_no_aplica_el_limite_de_cola():
    agente, _, _ = armar(ScriptLLM(), DIPLOMAS, limits=Limits(max_en_espera_por_sesion=0))
    agente._locks = _Cola(en_espera=99)
    # Sin tope de cola se pasa a adquirir el bloqueo (que acá falla a propósito).
    try:
        await agente.responder(mensaje("hola"))
    except AssertionError as e:
        assert "adquirir" in str(e)


async def test_una_opcion_guardada_sin_plantilla_se_resuelve_por_su_texto_en_el_menu_inicial():
    llm = ScriptLLM()
    agente, store, _ = armar(llm, DIPLOMAS)
    await _guardar(store, opciones=(Opcion("Ver posgrados", "Quiero ver los posgrados disponibles"),))
    r = await agente.responder(mensaje("1"))
    assert r.texto == "Encontramos 2 diplomas disponibles. Elija una opción para ver su información:"
    assert llm.cantidad == 0


async def test_cancelar_con_un_pedido_abierto_lo_cierra_sin_ia_y_sin_gastar_cuota():
    llm = ScriptLLM()
    agente, store, _ = armar(llm, DIPLOMAS, limits=Limits(max_mensajes_por_ventana=1))
    await _guardar(store, estado=EstadoConversacion(informacion=_pedido()))
    r = await agente.responder(mensaje("Cancelar"))
    assert r.texto == TEXTO_CANCELADO
    assert (await sesion_de(store)).estado.informacion is None
    assert llm.cantidad == 0


async def test_superado_el_limite_de_mensajes_responde_el_aviso_y_conserva_las_opciones():
    agente, store, _ = armar(
        ScriptLLM(), DIPLOMAS, limits=Limits(max_mensajes_por_ventana=1), reloj=lambda: 0.0
    )
    await agente.responder(mensaje("hola"))
    opciones = (await sesion_de(store)).opciones
    r = await agente.responder(mensaje("gracias"))
    assert r.texto == vistas.TEXTO_LIMITE_FRECUENCIA
    assert r.opciones == opciones


async def test_superado_el_limite_con_un_pedido_abierto_el_aviso_es_el_del_pedido_y_avisa_al_adaptador():
    agente, store, _ = armar(
        ScriptLLM(), DIPLOMAS, limits=Limits(max_mensajes_por_ventana=1, margen_pedido_activo=0), reloj=lambda: 0.0
    )
    await agente.responder(mensaje("hola"))
    await _guardar(store, estado=EstadoConversacion(informacion=_pedido()))
    avisos = []

    async def preparar(respuesta, sesion):
        avisos.append((respuesta.texto, sesion))

    await agente.responder(mensaje("mi nombre es Ana"), preparar=preparar)
    assert avisos == [(vistas.texto_limite_frecuencia(True), None)]


async def test_responder_con_preparar_le_entrega_la_sesion_en_vez_de_guardarla():
    agente, store, _ = armar(ScriptLLM(), DIPLOMAS)
    entregas = []

    async def preparar(respuesta, sesion):
        entregas.append((respuesta.texto, sesion))

    await agente.responder(mensaje("hola"), preparar=preparar)
    assert len(entregas) == 1 and entregas[0][1] is not None
    assert (await sesion_de(store)).history == []


async def test_abrir_ejecuta_la_respuesta_elegida_por_el_codigo_y_guarda_el_origen_en_el_historial():
    llm = ScriptLLM()
    agente, store, _ = armar(llm, DIPLOMAS)
    r = await agente.abrir(mensaje("(comentario en una publicación)"), "buscar_programas", {"consulta": "diploma"})
    assert r.texto == "Encontramos 2 diplomas sobre «diploma». Elija una opción para ver su información:"
    historial = (await sesion_de(store)).history
    assert historial[0].text == "(comentario en una publicación)"
    assert llm.cantidad == 0


async def test_registrar_apertura_guarda_un_turno_con_la_respuesta_fija():
    agente, store, _ = armar(ScriptLLM(), DIPLOMAS)
    llamadas = []

    async def preparar(respuesta, sesion):
        llamadas.append(sesion)

    await agente.registrar_apertura(
        mensaje("(comentario)"), Respuesta("Le enviamos un mensaje."), preparar=preparar,
    )
    assert [m.text for m in llamadas[0].history] == ["(comentario)", "Le enviamos un mensaje."]


async def test_adjunto_sin_texto_la_primera_vez_responde_el_aviso_fijo_con_menu_sin_ia():
    llm = ScriptLLM()
    agente, store, _ = armar(llm, DIPLOMAS)
    r = await agente.adjunto_sin_texto(mensaje(""))
    assert r.texto == vistas.TEXTO_ADJUNTO_SIN_TEXTO
    assert r.opciones == vistas.MENU_INICIAL
    assert (await sesion_de(store)).opciones == vistas.MENU_INICIAL
    assert llm.cantidad == 0


async def test_adjunto_sin_texto_cuando_ya_se_aviso_no_repite_y_no_guarda_nada():
    agente, store, _ = armar(ScriptLLM(), DIPLOMAS)
    await agente.adjunto_sin_texto(mensaje(""))
    historial = list((await sesion_de(store)).history)
    assert await agente.adjunto_sin_texto(mensaje("")) is None
    assert (await sesion_de(store)).history == historial


async def test_adjunto_sin_texto_cuando_el_aviso_salio_del_historial_vuelve_a_avisar():
    agente, store, _ = armar(ScriptLLM(), DIPLOMAS, limits=Limits(history_max_messages=2))
    await agente.adjunto_sin_texto(mensaje(""))
    await agente.reply(mensaje("hola"))
    r = await agente.adjunto_sin_texto(mensaje(""))
    assert r.texto == vistas.TEXTO_ADJUNTO_SIN_TEXTO


async def test_un_pedido_vencido_y_una_confirmacion_suelta_explica_que_venció_y_ofrece_el_menu():
    agente, store, _ = armar(ScriptLLM(), DIPLOMAS)
    await _guardar(store, estado=EstadoConversacion(pedido_expirado=True))
    r = await agente.responder(mensaje("Sí, confirmo"))
    assert r.texto == vistas.TEXTO_PEDIDO_EXPIRADO
    assert r.opciones == vistas.MENU_INICIAL
    assert (await sesion_de(store)).estado.pedido_expirado is False


async def test_un_pedido_vencido_y_un_mensaje_que_no_se_entiende_explica_que_venció():
    agente, store, _ = armar(ScriptLLM(elegir("inexistente")), DIPLOMAS)
    await _guardar(store, estado=EstadoConversacion(pedido_expirado=True))
    r = await agente.responder(mensaje("asdf qwer"))
    assert r.texto == vistas.TEXTO_PEDIDO_EXPIRADO


async def test_un_pedido_vencido_y_una_consulta_nueva_se_atiende_normalmente():
    agente, store, _ = armar(ScriptLLM(elegir("buscar_programas", consulta="diploma")), DIPLOMAS)
    await _guardar(store, estado=EstadoConversacion(pedido_expirado=True))
    r = await agente.responder(mensaje("qué diplomas tienen"))
    assert r.texto.startswith("Encontramos 2 diplomas")


async def test_un_numero_suelto_sin_opciones_ni_pedido_vuelve_al_menu():
    llm = ScriptLLM()
    agente, _, _ = armar(llm, DIPLOMAS)
    r = await agente.responder(mensaje("2"))
    assert r.texto == vistas.TEXTO_VOLVER_AL_MENU
    assert r.opciones == vistas.MENU_INICIAL
    assert llm.cantidad == 0


_SALUDO = [Message(role="assistant", text="Hola, ¿en qué podemos ayudarle?")]


async def test_un_numero_con_opciones_vencidas_y_conversacion_previa_elige_del_menu_inicial():
    llm = ScriptLLM()
    agente, store, _ = armar(llm, DIPLOMAS)
    await _guardar(store, history=_SALUDO)
    r = await agente.responder(mensaje("3"))
    assert r.texto != vistas.TEXTO_VOLVER_AL_MENU
    assert llm.cantidad == 0


async def test_un_numero_fuera_del_menu_con_opciones_vencidas_y_conversacion_previa_vuelve_al_menu():
    agente, store, _ = armar(ScriptLLM(), DIPLOMAS)
    await _guardar(store, history=_SALUDO)
    r = await agente.responder(mensaje("9"))
    assert r.texto == vistas.TEXTO_VOLVER_AL_MENU


async def test_con_un_pedido_abierto_y_otro_programa_en_foco_no_interpreta_el_mensaje_como_dato():
    llm = ScriptLLM()
    agente, store, _ = armar(llm, DIPLOMAS)
    await _guardar(store, estado=EstadoConversacion(informacion=_pedido(FOCO_A)))
    m = IncomingMessage("consola:u1", "u1", "hola", foco=FOCO_B)
    await agente.responder(m)
    assert llm.cantidad == 0
    assert (await sesion_de(store)).estado.foco == FOCO_B


async def test_con_un_pedido_sin_programa_y_un_foco_no_interpreta_el_mensaje_como_dato():
    llm = ScriptLLM()
    agente, store, _ = armar(llm, DIPLOMAS)
    await _guardar(store, estado=EstadoConversacion(informacion=_pedido(None, EtapaInformacion.ELIGIENDO_PROGRAMA)))
    await agente.responder(IncomingMessage("consola:u1", "u1", "hola", foco=FOCO_A))
    assert llm.cantidad == 0


async def test_con_un_pedido_abierto_y_agotado_el_tope_de_ia_responde_el_aviso_del_pedido():
    agente, store, _ = armar(
        ScriptLLM(), DIPLOMAS, limits=Limits(max_llamadas_ia_globales_por_ventana=1), reloj=lambda: 0.0
    )
    agente._limitador.admitir_llamada_ia()
    await _guardar(store, estado=EstadoConversacion(informacion=_pedido()))
    r = await agente.responder(mensaje("mi nombre es Ana"))
    assert r.texto == vistas.texto_limite_frecuencia(True)


async def test_sin_pedido_y_agotado_el_tope_de_ia_responde_el_aviso_comun():
    agente, _, _ = armar(
        ScriptLLM(), DIPLOMAS, limits=Limits(max_llamadas_ia_globales_por_ventana=1), reloj=lambda: 0.0
    )
    agente._limitador.admitir_llamada_ia()
    r = await agente.responder(mensaje("qué diplomas tienen"))
    assert r.texto == vistas.texto_limite_frecuencia(False)


async def test_con_un_pedido_abierto_y_otra_consulta_la_atiende_y_deja_el_pedido_abierto():
    llm = ScriptLLM(interpretar("otra_consulta"), elegir("buscar_programas", consulta="diploma"))
    agente, store, _ = armar(llm, DIPLOMAS)
    await _guardar(store, estado=EstadoConversacion(informacion=_pedido()))
    r = await agente.responder(mensaje("qué diplomas tienen"))
    assert r.texto.startswith("Encontramos 2 diplomas")
    assert (await sesion_de(store)).estado.informacion is not None


async def test_una_referencia_sin_programa_identificado_va_al_selector_sin_el_historial_previo():
    llm = ScriptLLM(elegir("no_entendi"))
    agente, store, _ = armar(llm, DIPLOMAS)
    await _guardar(store, history=[Message("user", "antes")], estado=EstadoConversacion(foco=FOCO_A))
    m = IncomingMessage("consola:u1", "u1", "info", origen="(compartió la publicación)")
    await agente.responder(m)
    _, _, historial = llm.llamadas[0]
    assert [h.text.split("\n")[0] for h in historial] == ["(compartió la publicación)", "info"]
    assert (await sesion_de(store)).estado.foco is None


async def test_una_pregunta_general_de_proximas_aperturas_no_gasta_ia():
    llm = ScriptLLM()
    agente, _, _ = armar(llm, DIPLOMAS)
    await agente.responder(mensaje("qué abre pronto"))
    assert llm.cantidad == 0


async def test_texto_libre_desde_un_anuncio_sin_programa_pregunta_en_vez_de_decir_que_no_se_entendio():
    agente, store, llm = armar(ScriptLLM(elegir("no_entendi")))
    r = await agente.responder(IncomingMessage("consola:u1", "u1", "¿Costos?", origen="(respondió a un anuncio)"))
    assert r.texto == vistas.TEXTO_REFERENCIA_ACLARAR
    assert r.opciones == vistas.MENU_INICIAL
