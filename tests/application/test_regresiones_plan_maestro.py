"""Regresiones del plan maestro sobre «Más información»: caracterización con diálogos sintéticos.

Cada prueba lleva su etiqueta (R0x / IG-00x / #issue). Si la conducta actual no es la esperada,
la prueba está marcada xfail estricto con lo observado; al corregirse el código, el xfail avisa.
"""

import pytest
from helpers import ScriptLLM, armar, con_foco, elegir, interpretar, mensaje, sesion_de

from asistente.application.messages import PREFIJO_CONFIRMACION
from asistente.application.ports import Sesion
from asistente.application.respuestas import vistas
from asistente.domain.consulta_informacion import EtapaInformacion
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Foco

FOCO = Foco(Categoria.OFERTA, 17, "Maestría en Género")
ANA = {
    "nombre": "Ana",
    "apellido": "Prueba",
    "correo": "ana@example.com",
    "pais": "Uruguay",
    "profesion": "Docente",
    "nivel_academico": "Título universitario",
}
# Frases que delatan que se reinició la captura de datos.
REINICIO = ("Para enviarle más información", "necesitamos", "Indíquenos")
NO_ENTENDI = (elegir("no_entendi"),) * 4


async def _proceso(store):
    return (await sesion_de(store)).estado.informacion


async def _hasta_resumen(*extra):
    """Foco en un programa, pedido de información y todos los datos de Ana: queda en CONFIRMANDO."""
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **ANA), *extra)
    agente, store, registro = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    resumen = await agente.responder(mensaje("Soy Ana Prueba, ana@example.com"))
    return agente, store, registro, resumen


async def test_53_no_se_registra_nada_antes_de_la_confirmacion_explicita():
    """#53: el registro ocurre solo tras confirmar; ni capturar ni ver el resumen registran.

    Ver también test_proceso_informacion.py::test_confirmar_registra_una_vez_con_los_datos_normalizados.
    """
    agente, store, registro, resumen = await _hasta_resumen()
    assert (await _proceso(store)).etapa is EtapaInformacion.CONFIRMANDO
    assert len(registro.consultas) == 0
    await agente.responder(mensaje("sí"))
    assert len(registro.consultas) == 1


async def test_r01_un_segundo_enviar_no_registra_de_nuevo_ni_reinicia_la_captura():
    """R01 / IG-001 / #78: tras registrar, repetir «Sí, enviar» (token y texto) no duplica ni pide datos."""
    agente, store, registro, resumen = await _hasta_resumen(*NO_ENTENDI)
    token = resumen.opciones[0].valor
    assert token.startswith(PREFIJO_CONFIRMACION)
    await agente.responder(mensaje(token))
    assert len(registro.consultas) == 1
    for texto in (token, "Sí, enviar"):
        r = await agente.responder(mensaje(texto))
        assert len(registro.consultas) == 1, f"registró de nuevo con {texto!r}"
        assert not any(f in r.texto for f in REINICIO), r.texto
    assert await _proceso(store) is None


async def test_r01_si_el_modelo_elige_pedir_informacion_tras_registrar_no_reabre_la_captura():
    """R01 / IG-001 / #78: caso observado en conversaciones reales, el modelo elige pedir_informacion."""
    agente, store, registro, resumen = await _hasta_resumen(elegir("pedir_informacion"), *NO_ENTENDI)
    await agente.responder(mensaje(resumen.opciones[0].valor))
    assert len(registro.consultas) == 1
    r = await agente.responder(mensaje("Sí, enviar"))
    assert len(registro.consultas) == 1
    assert not any(f in r.texto for f in REINICIO), r.texto
    assert await _proceso(store) is None


async def test_r02_cancelar_la_correccion_conserva_los_datos_y_el_pedido_abierto():
    """R02 / IG-002 / #34, #36: en revisión, «Corregir un dato» y luego «Cancelar» vuelve al resumen, no cancela todo."""
    agente, store, registro, _ = await _hasta_resumen(interpretar("continuar"), *NO_ENTENDI)
    await agente.responder(mensaje("Quiero corregir un dato"))
    r = await agente.responder(mensaje("Cancelar"))
    proceso = await _proceso(store)
    assert proceso is not None, f"se canceló todo: {r.texto!r}"
    assert proceso.datos.correo == "ana@example.com"
    assert len(registro.consultas) == 0


async def test_r01_un_tercer_enviar_tambien_se_contesta_sin_ia():
    agente, store, registro, resumen = await _hasta_resumen(elegir("pedir_informacion"), *NO_ENTENDI)
    await agente.responder(mensaje(resumen.opciones[0].valor))
    for _ in range(2):
        r = await agente.responder(mensaje("Sí, enviar"))
        assert r.texto == vistas.TEXTO_YA_REGISTRADA
    assert len(registro.consultas) == 1


async def test_r01_repetir_un_envio_simulado_no_confirma_un_registro_real():
    agente, store, registro, resumen = await _hasta_resumen(elegir("pedir_informacion"), *NO_ENTENDI)
    registro.estado = "simulada"
    token = resumen.opciones[0].valor
    assert "no se registró ninguna consulta" in (await agente.responder(mensaje(token))).texto

    for texto in (token, "Sí, enviar"):
        respuesta = await agente.responder(mensaje(texto))
        assert "no se registró ninguna consulta" in respuesta.texto
    assert len(registro.consultas) == 1
    assert await _proceso(store) is None


async def test_r01_el_recibo_vale_solo_para_el_turno_siguiente():
    agente, store, registro, resumen = await _hasta_resumen(*NO_ENTENDI)
    await agente.responder(mensaje(resumen.opciones[0].valor))
    assert (await sesion_de(store)).estado.registro_reciente
    await agente.responder(mensaje("hola"))
    assert (await sesion_de(store)).estado.registro_reciente == ""
    r = await agente.responder(mensaje("sí"))
    assert r.texto != vistas.TEXTO_YA_REGISTRADA


async def test_r02_cancelar_explicito_durante_la_correccion_cancela_todo():
    agente, store, registro, _ = await _hasta_resumen(interpretar("continuar"), *NO_ENTENDI)
    await agente.responder(mensaje("Quiero corregir un dato"))
    await agente.responder(mensaje("No quiero recibir más información"))
    assert await _proceso(store) is None


async def test_r02_volver_al_resumen_genera_una_confirmacion_nueva():
    agente, store, registro, _ = await _hasta_resumen(interpretar("continuar"), *NO_ENTENDI)
    await agente.responder(mensaje("Quiero corregir un dato"))
    anterior = (await _proceso(store)).id_resumen
    r = await agente.responder(mensaje("Volver al resumen sin cambios"))
    proceso = await _proceso(store)
    assert proceso.etapa is EtapaInformacion.CONFIRMANDO and proceso.id_resumen != anterior
    assert r.opciones[0].valor == f"{PREFIJO_CONFIRMACION}{proceso.id_resumen}"


async def test_r05_dos_postbacks_iguales_de_elegir_programa_piden_los_datos_una_sola_vez():
    """R05 / IG-006 / #78, #100: el mismo postback de elegir programa dos veces no duplica el pedido de datos."""
    from helpers import RepoProgramas, oferta, resumen

    nombre = "Diploma en Archivística"
    repo = RepoProgramas([resumen(17, nombre, "diploma")], [oferta(17, nombre, "diploma")])
    llm = ScriptLLM(elegir("pedir_informacion", programa="Archivística jurídica"), interpretar("continuar"), *NO_ENTENDI)
    agente, store, registro = armar(llm, repo)
    r0 = await agente.responder(mensaje("Precio de Archivística jurídica"))
    postback = r0.opciones[0].texto_al_elegir
    r1 = await agente.responder(mensaje(postback))
    assert "necesitamos estos datos" in r1.texto
    r2 = await agente.responder(mensaje(postback))
    assert "Para enviarle más información" not in r2.texto, r2.texto
    assert (await _proceso(store)).programa.id == 17
    assert len(registro.consultas) == 0


@pytest.mark.xfail(strict=True, reason="R09/IG-010: «gracias» con interpretación «continuar» devuelve el pedido genérico «Todavía necesitamos: correo electrónico, país de residencia, profesión (opcional), nivel académico.»")
async def test_r09_un_gracias_mientras_se_recopilan_datos_no_se_trata_como_dato_ni_los_pierde():
    """R09 / IG-010: «gracias» en plena captura no repite el pedido genérico y conserva lo cargado."""
    llm = ScriptLLM(
        elegir("pedir_informacion"), interpretar("continuar", nombre="Ana", apellido="Prueba"),
        interpretar("continuar"), *NO_ENTENDI,
    )
    agente, store, registro = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    await agente.responder(mensaje("Ana Prueba"))
    r = await agente.responder(mensaje("gracias"))
    assert not r.texto.startswith("Todavía necesitamos"), r.texto
    proceso = await _proceso(store)
    assert proceso is not None and (proceso.datos.nombre, proceso.datos.apellido) == ("Ana", "Prueba")
    assert len(registro.consultas) == 0


@pytest.mark.parametrize("caso", ["si_sin_revision", "token_viejo_sin_pedido", "token_viejo_con_revision", "token_vencido"])
async def test_r22_un_si_sin_revision_o_un_token_viejo_no_registran(caso):
    """R22 / IG-022 / #82: ni «sí» sin resumen abierto ni un `confirmar-consulta:<id viejo>` registran."""
    viejo = f"{PREFIJO_CONFIRMACION}id-viejo-0000"
    llm = ScriptLLM(*NO_ENTENDI, interpretar("continuar"), *NO_ENTENDI)
    agente, store, registro = armar(llm)
    if caso == "token_vencido":
        await store.save("consola:u1", Sesion(estado=EstadoConversacion(pedido_expirado=True)))
    elif caso == "token_viejo_con_revision":
        agente, store, registro, _ = await _hasta_resumen(interpretar("continuar"), *NO_ENTENDI)
    texto = "sí" if caso == "si_sin_revision" else viejo
    await agente.responder(mensaje(texto))
    assert len(registro.consultas) == 0


@pytest.mark.xfail(strict=True, reason="R04/IG-005: un nivel inválido descarta toda la extracción (ValidationError); solo sobrevive el correo por regex y se vuelve a pedir nombre, apellido, país, profesión y nivel")
async def test_r04_un_campo_invalido_no_descarta_los_validos_y_solo_se_vuelve_a_pedir_ese():
    """R04 / IG-005 / #31: nombre y correo válidos más un nivel inválido: se conservan y se pide solo el nivel."""
    llm = ScriptLLM(
        elegir("pedir_informacion"),
        interpretar("continuar", **{**ANA, "nivel_academico": "Doctorado en Marte"}),
        *NO_ENTENDI,
    )
    agente, store, registro = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    r = await agente.responder(mensaje("Soy Ana Prueba, ana@example.com, de Uruguay, docente, doctorado en Marte"))
    datos = (await _proceso(store)).datos
    assert (datos.nombre, datos.correo) == ("Ana", "ana@example.com"), r.texto
    assert datos.faltantes() == ["nivel_academico"], r.texto
    assert len(registro.consultas) == 0
