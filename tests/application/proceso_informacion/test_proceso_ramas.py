"""Ramas del proceso de pedir más información que los recorridos completos no tocan."""

from helpers import (
    DATOS,
    RepoProgramas,
    ScriptLLM,
    armar,
    elegir,
    interpretar,
    mensaje,
    oferta,
    resumen,
)

from asistente.application.ports import Sesion
from asistente.application.proceso_informacion import (
    TEXTO_ELEGIR_PROGRAMA,
    TEXTO_ELEGIR_PROGRAMA_DE_NUEVO,
)
from asistente.domain.consulta_informacion import DatosContacto, EtapaInformacion, ProcesoInformacion, aplicar
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Foco

FOCO = Foco(Categoria.OFERTA, 17, "Maestría en Género")


async def _con_proceso(store, proceso, foco=None):
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=foco, informacion=proceso)))


async def test_eligiendo_programa_sin_pista_nueva_no_repite_la_pregunta_y_ofrece_salidas():
    agente, store, _ = armar(ScriptLLM(interpretar("continuar")))
    await _con_proceso(store, ProcesoInformacion(EtapaInformacion.ELIGIENDO_PROGRAMA, DatosContacto(), None, ""))
    r = await agente.responder(mensaje("no sé"))
    assert r.texto == TEXTO_ELEGIR_PROGRAMA_DE_NUEVO
    assert [o.titulo for o in r.opciones] == [
        "Ver posgrados", "Qué abre pronto", "Cancelar", "Escribir a Inscripciones"
    ]


async def test_pedir_informacion_sin_programa_ni_foco_pregunta_de_cual_con_opciones():
    agente, _, _ = armar(ScriptLLM(elegir("pedir_informacion")))
    r = await agente.responder(mensaje("quiero información"))
    assert r.texto == TEXTO_ELEGIR_PROGRAMA
    assert [o.titulo for o in r.opciones] == ["Ver posgrados", "Qué abre pronto", "Cancelar"]


async def test_cancelar_desde_las_opciones_de_elegir_programa_cierra_el_pedido():
    agente, store, _ = armar(ScriptLLM(elegir("pedir_informacion")))
    await agente.responder(mensaje("quiero información"))
    r = await agente.responder(mensaje("3"))
    assert "No se envió ni se guardó nada" in r.texto
    assert (await store.load("consola:u1")).estado.informacion is None


async def test_nivel_pendiente_con_profesion_respondida_se_guarda_como_profesion():
    agente, store, _ = armar(ScriptLLM(interpretar("continuar", profesion="Docente")))
    datos, _ = aplicar(DatosContacto(), {k: v for k, v in DATOS.items() if k not in ("nivel_academico", "profesion")})
    await _con_proceso(store, ProcesoInformacion(EtapaInformacion.RECOPILANDO, datos, FOCO), FOCO)
    r = await agente.responder(mensaje("Docente"))
    assert (await store.load("consola:u1")).estado.informacion.datos.profesion == "Docente"
    assert r.texto == "¿Cuál es su nivel académico?"


async def test_solo_falta_el_nivel_y_no_dieron_profesion_la_pregunta_no_ofrece_enviar_todo_junto():
    agente, store, _ = armar(ScriptLLM(interpretar("continuar")))
    datos, _ = aplicar(DatosContacto(), {k: v for k, v in DATOS.items() if k not in ("nivel_academico", "profesion")})
    await _con_proceso(store, ProcesoInformacion(EtapaInformacion.RECOPILANDO, datos, FOCO), FOCO)
    r = await agente.responder(mensaje("no sé"))
    assert r.texto == "¿Cuál es su nivel académico? Si quiere, indíquenos también su profesión."


async def test_eligiendo_programa_con_nombre_exacto_lo_identifica_y_conserva_el_id_del_pedido():
    repo = RepoProgramas([resumen(17, "Maestría en Género", "maestria")], ofertas=[oferta(17, "Maestría en Género")])
    agente, store, _ = armar(ScriptLLM(interpretar("continuar", programa="Maestría en Género")), repo)
    previo = ProcesoInformacion(EtapaInformacion.ELIGIENDO_PROGRAMA, DatosContacto(), None, "", id_proceso="abc123")
    await _con_proceso(store, previo)
    await agente.reply(mensaje("la de género"))
    proceso = (await store.load("consola:u1")).estado.informacion
    assert proceso.programa.id == 17 and proceso.id_proceso == "abc123"


async def test_confirmacion_vencida_en_recopilacion_avisa_que_la_anterior_vencio():
    agente, store, _ = armar(ScriptLLM(interpretar("continuar")))
    proceso = ProcesoInformacion(
        EtapaInformacion.RECOPILANDO, DatosContacto(), FOCO, confirmacion_expirada=True
    )
    await _con_proceso(store, proceso, FOCO)
    texto = await agente.reply(mensaje("hola de nuevo"))
    assert "La confirmación anterior venció por inactividad." in texto


async def test_con_todos_los_datos_completos_se_le_pregunta_que_dato_quiere_corregir():
    llm = ScriptLLM(interpretar("continuar"))
    agente, store, _ = armar(llm)
    datos, _ = aplicar(DatosContacto(), DATOS)
    await _con_proceso(store, ProcesoInformacion(EtapaInformacion.RECOPILANDO, datos, FOCO), FOCO)
    await agente.reply(mensaje("no"))
    sistema = llm.llamadas[0][1]
    assert "Se le preguntó qué dato quiere corregir." in sistema


async def test_si_la_interpretacion_no_valida_se_trata_como_continuar():
    agente, store, _ = armar(ScriptLLM(interpretar("accion_inexistente")))
    await _con_proceso(store, ProcesoInformacion(EtapaInformacion.RECOPILANDO, DatosContacto(), FOCO), FOCO)
    texto = await agente.reply(mensaje("algo raro"))
    assert "necesitamos estos datos" in texto or "nombre" in texto


async def test_si_el_programa_identificado_ya_no_tiene_ficha_vuelve_a_preguntar_de_cual():
    repo = RepoProgramas([resumen(17, "Maestría en Género", "maestria")], ofertas=[])
    agente, store, _ = armar(ScriptLLM(elegir("pedir_informacion", programa="Maestría en Género")), repo)
    await agente.reply(mensaje("precio de la maestría en género"))
    proceso = (await store.load("consola:u1")).estado.informacion
    assert proceso.etapa is EtapaInformacion.ELIGIENDO_PROGRAMA and proceso.programa is None


async def test_si_el_modelo_no_llama_a_la_funcion_se_trata_como_continuar():
    from asistente.application.llm import LLMReply

    class SinLlamadas(ScriptLLM):
        async def generate(self, *args, **kwargs):
            return LLMReply(tool_calls=())

    agente, store, _ = armar(SinLlamadas())
    await _con_proceso(store, ProcesoInformacion(EtapaInformacion.RECOPILANDO, DatosContacto(), FOCO), FOCO)
    assert "nombre" in await agente.reply(mensaje("algo"))
