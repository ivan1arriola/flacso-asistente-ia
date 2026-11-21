"""Elegir una opción escribiendo su número o su posición, y el enmascarado de datos. Sin red."""

import json

import pytest
from helpers import CORREO, RepoProgramas, ScriptLLM, armar, elegir, mensaje, oferta, resumen, sesion_de

from asistente.application.formato import enmascarar_datos_personales
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
from asistente.application.respuestas import vistas
from asistente.application.seleccion import resolver_opcion
from asistente.infrastructure.storage.serialization import a_dict, desde_dict

OPCIONES = (
    Opcion("Ver programa", url="https://x.org"),  # un enlace no cuenta: no se elige
    Opcion("Diploma en Género", "Quiero ver la información de «Diploma en Género»"),
    Opcion("Diploma en Infancias", "Quiero ver la información de «Diploma en Infancias»"),
    Opcion("Diploma en Salud", "Quiero ver la información de «Diploma en Salud»"),
)


@pytest.mark.parametrize(
    ("texto", "titulo"),
    [
        ("1", "Diploma en Género"), ("2", "Diploma en Infancias"), (" 3 ", "Diploma en Salud"),
        ("la primera", "Diploma en Género"), ("La segunda", "Diploma en Infancias"),
        ("el tercero", "Diploma en Salud"), ("la última", "Diploma en Salud"), ("la 2", "Diploma en Infancias"),
        ("opción 1", "Diploma en Género"), ("quiero la segunda", "Diploma en Infancias"),
        ("dos", "Diploma en Infancias"), ("la segunda opción", "Diploma en Infancias"),
    ],
)
def test_referencias_que_se_entienden(texto, titulo):
    assert resolver_opcion(texto, OPCIONES).titulo == titulo


@pytest.mark.parametrize(
    "texto", ["", "hola", "sí", "4", "0", "2 maestrías", "la segunda maestría de género", "quiero info", "1 y 2"]
)
def test_lo_que_no_es_una_referencia_clara_no_se_toma_como_eleccion(texto):
    assert resolver_opcion(texto, OPCIONES) is None


def test_sin_opciones_no_hay_nada_que_elegir():
    assert resolver_opcion("1", ()) is None
    assert resolver_opcion("1", (Opcion("Ver", url="https://x.org"),)) is None


@pytest.mark.parametrize("entrada", ["2", "la segunda", "Quiero ver la información de «Diploma en Infancias»"])
async def test_la_segunda_se_resuelve_sin_llamar_al_llm(entrada):
    repo = RepoProgramas(
        [resumen(10, "Diploma en Género", "diploma"), resumen(11, "Diploma en Infancias", "diploma")],
        ofertas=[oferta(11, "Diploma en Infancias", "diploma")],
    )
    llm = ScriptLLM(
        elegir("buscar_programas", consulta="diploma"),
        elegir("ficha_programa", programa="Diploma en Infancias"),
    )
    agente, store, _ = armar(llm, repo)
    await agente.responder(mensaje("qué diplomas hay"))
    cantidad = llm.cantidad
    respuesta = await agente.responder(mensaje(entrada))
    assert "Diploma en Infancias" in respuesta.texto
    assert llm.cantidad - cantidad == 0


async def test_elegir_tipo_conserva_el_tema_de_la_busqueda_sin_llamar_al_llm():
    repo = RepoProgramas([
        resumen(1, "Diploma en Género", "diploma"),
        resumen(2, "Maestría en Género", "maestria"),
        resumen(3, "Diploma en Infancias", "diploma"),
    ])
    llm = ScriptLLM(elegir("buscar_programas", consulta="género"), elegir("buscar_programas", tipo="diploma"))
    agente, store, _ = armar(llm, repo)
    await agente.responder(mensaje("qué hay sobre género"))
    sesion = await sesion_de(store)
    await store.save(mensaje("").session_key, desde_dict(json.loads(json.dumps(a_dict(sesion)))))
    respuesta = await agente.responder(mensaje("Me interesan los diplomas"))
    assert [o.titulo for o in respuesta.opciones] == ["Diploma en Género"]
    assert llm.cantidad == 1


@pytest.mark.parametrize("consulta", ["posgrados", "cursos", "programas", "propuestas", "ofertas", "Ver los posgrados disponibles"])
async def test_consulta_generica_del_selector_lista_el_tipo_sin_buscar_por_tema(consulta):
    repo = RepoProgramas([
        resumen(1, "Diploma en Género", "diploma"),
        resumen(2, "Diplomado en Salud", "diplomado"),
    ])
    llm = ScriptLLM(elegir("buscar_programas", consulta=consulta))
    agente, _, _ = armar(llm, repo)
    tipos = await agente.responder(mensaje("¿Cuál es su oferta académica?"))
    assert tipos.texto == "¿Qué tipo de propuesta le interesa?"
    respuesta = await agente.responder(mensaje("Me interesan los diplomados"))
    assert [o.titulo for o in respuesta.opciones] == ["Diplomado en Salud"]
    assert llm.cantidad == 1


@pytest.mark.parametrize("entrada", ["1", "Ver posgrados", "Quiero ver los posgrados disponibles"])
async def test_opcion_de_posgrados_guardada_por_version_anterior_se_resuelve_sin_ia(entrada):
    repo = RepoProgramas([resumen(1, "Diplomado en Salud", "diplomado")])
    llm = ScriptLLM(elegir("fuera_de_alcance"))
    agente, store, _ = armar(llm, repo)
    opcion_anterior = Opcion("Ver posgrados", "Quiero ver los posgrados disponibles")
    await store.save(mensaje(entrada).session_key, Sesion(opciones=(opcion_anterior,)))
    respuesta = await agente.responder(mensaje(entrada))
    assert [o.titulo for o in respuesta.opciones] == ["Diplomado en Salud"]
    assert llm.cantidad == 0


@pytest.mark.parametrize("entrada", ["2", "dos", "la segunda"])
async def test_una_referencia_sin_opciones_guardadas_y_con_conversacion_previa_vale_contra_el_menu_inicial(entrada):
    repo = RepoProgramas([resumen(10, "Diploma en Género", "diploma"), resumen(11, "Diploma en Infancias", "diploma")])
    llm = ScriptLLM(
        elegir("buscar_programas", consulta="diploma"), elegir("contacto"), elegir("fuera_de_alcance")
    )
    agente, store, _ = armar(llm, repo)
    await agente.responder(mensaje("qué diplomas hay"))
    await agente.responder(mensaje("quiero un correo"))  # una respuesta sin opciones: las anteriores caducan
    respuesta = await agente.responder(mensaje(entrada))
    assert respuesta.texto != vistas.TEXTO_VOLVER_AL_MENU  # «2» es «Qué abre pronto» del menú fijo
    assert llm.cantidad == 2  # sin IA para resolverlo


@pytest.mark.parametrize("entrada,opciones", [
    ("2027", ()), ("+59899123456", ()), ("12345678", ()), ("2", (vistas.PEDIR_INFORMACION,)),
    ("Pedir información", ()),
])
async def test_el_selector_recibe_el_texto_cuando_no_hay_una_opcion_aplicable(entrada, opciones):
    llm = ScriptLLM(elegir("contacto", institucional=True))
    agente, store, _ = armar(llm, correo=CORREO)
    await store.save(mensaje(entrada).session_key, Sesion(opciones=opciones))
    respuesta = await agente.responder(mensaje(entrada))
    assert CORREO in respuesta.texto
    assert llm.cantidad == 1


async def test_dentro_de_la_confirmacion_el_1_es_si_enviar():
    from helpers import DATOS, interpretar, con_foco
    from asistente.domain.programas import Categoria, Foco

    llm = ScriptLLM(
        elegir("pedir_informacion"), interpretar("continuar", **DATOS), interpretar("confirmar")
    )
    agente, store, registro = armar(llm)
    await con_foco(store, Foco(Categoria.OFERTA, 17, "Maestría en Género"))
    for texto in ("precio?", "mis datos", "1"):
        await agente.responder(mensaje(texto))
    assert len(registro.consultas) == 1
    assert llm.llamadas[-1][2][0].text == "Sí, confirmo el envío"  # lo que dice quien toca «Sí, enviar»


def test_las_opciones_vigentes_se_guardan_con_la_sesion():
    sesion = Sesion(opciones=OPCIONES)
    leida = desde_dict(json.loads(json.dumps(a_dict(sesion))))
    assert leida.opciones == OPCIONES


def test_una_sesion_guardada_antes_de_este_cambio_se_lee_sin_opciones():
    viejo = {"v": 2, "estado": {"etapa": "inicio", "foco": None}, "history": []}
    assert desde_dict(viejo).opciones == ()


# --- Enmascarado de datos personales -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("mi correo es ana.perez+flacso@mail.com.uy, gracias", "mi correo es (correo), gracias"),
        ("llamame al +598 99 123 456", "llamame al (teléfono)"),
        ("099123456", "(teléfono)"),
        ("(02) 400-1234", "(teléfono)"),
        ("(02) 400-12 interno 5", "(02) 400-12 interno 5"),  # 7 dígitos: no alcanza para un teléfono
        ("empieza el 04/11/2026 y cuesta 2026", "empieza el 04/11/2026 y cuesta 2026"),
        ("qué maestrías hay?", "qué maestrías hay?"),
    ],
)
def test_enmascarado(texto, esperado):
    assert enmascarar_datos_personales(texto) == esperado
