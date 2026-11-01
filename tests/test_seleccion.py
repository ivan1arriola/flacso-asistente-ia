"""Elegir una opción escribiendo su número o su posición, y el enmascarado de datos. Sin red."""

import json

import pytest
from helpers import RepoProgramas, ScriptLLM, armar, elegir, mensaje, resumen, sesion_de

from asistente.application.formato import enmascarar_datos_personales
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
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


async def test_la_segunda_se_resuelve_con_la_lista_mostrada_antes():
    repo = RepoProgramas([resumen(10, "Diploma en Género", "diploma"), resumen(11, "Diploma en Infancias", "diploma")])
    llm = ScriptLLM(
        elegir("buscar_programas", consulta="diploma"),
        elegir("ficha_programa", programa="Diploma en Infancias"),
    )
    agente, store, _ = armar(llm, repo)
    await agente.responder(mensaje("qué diplomas hay"))
    await agente.responder(mensaje("la segunda"))
    # El selector recibe lo mismo que si hubiera tocado la segunda opción.
    assert llm.llamadas[1][2][-1].text == "Quiero ver la información de «Diploma en Infancias»"


async def test_las_opciones_valen_solo_para_el_mensaje_siguiente():
    repo = RepoProgramas([resumen(10, "Diploma en Género", "diploma"), resumen(11, "Diploma en Infancias", "diploma")])
    llm = ScriptLLM(
        elegir("buscar_programas", consulta="diploma"), elegir("contacto"), elegir("fuera_de_alcance")
    )
    agente, store, _ = armar(llm, repo)
    await agente.responder(mensaje("qué diplomas hay"))
    await agente.responder(mensaje("quiero un correo"))  # una respuesta sin opciones: las anteriores caducan
    await agente.responder(mensaje("2"))
    assert llm.llamadas[2][2][-1].text == "2"  # ya no es una elección: va tal cual al selector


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
