"""El agente: elegir una respuesta del catálogo, ejecutarla y guardar el turno. Sin red."""

import asyncio
from dataclasses import replace

import pytest
from helpers import (
    RepoProgramas,
    armar,
    elegir,
    mensaje,
    oferta,
    resumen,
    ScriptLLM,
    sesion_de,
)

from asistente.application.guardrails import trim_history
from asistente.application.llm import Message, ToolCall, ToolResult
from asistente.application.respuestas import vistas
from asistente.domain.ports import FuenteNoDisponible
from asistente.infrastructure.gemini.client import _to_content, _to_reply

CATALOGO = RepoProgramas(
    [
        resumen(1, "Diploma en Género", "diploma"),
        resumen(2, "Diploma en Infancias", "diploma"),
    ]
)


# --- El selector elige y el código arma la respuesta ----------------------------------


async def test_el_modelo_elige_la_respuesta_y_el_texto_lo_arma_el_codigo():
    llm = ScriptLLM(elegir("buscar_programas", consulta="diploma"))
    agente, _, _ = armar(llm, CATALOGO)
    r = await agente.responder(mensaje("qué diplomas tienen?"))
    assert r.texto == "Encontramos 2 diplomas sobre «diploma». Elija una opción para ver su información:"
    assert [o.titulo for o in r.opciones] == ["Diploma en Género", "Diploma en Infancias"]
    assert llm.cantidad == 1  # una sola llamada a la IA por mensaje


async def test_la_misma_eleccion_da_siempre_el_mismo_texto():
    respuestas = []
    for _ in range(2):
        agente, _, _ = armar(ScriptLLM(elegir("buscar_programas", consulta="diploma")), CATALOGO)
        respuestas.append(await agente.responder(mensaje("qué diplomas tienen?")))
    assert respuestas[0] == respuestas[1]


@pytest.mark.parametrize("consulta,tipo,otro_tipo", [
    ("infancias", "diplomado", True),
    ("infancias y psicología clínica", "diploma", False),
])
async def test_buscar_programas_pide_confirmar_aunque_haya_una_sola_coincidencia_aproximada(
    consulta, tipo, otro_tipo,
):
    nombre = "Diploma en Infancias"
    repo = RepoProgramas([resumen(2, nombre, "diploma")], [oferta(2, nombre, "diploma")])
    llm = ScriptLLM(elegir("buscar_programas", consulta=consulta, tipo=tipo))
    agente, store, _ = armar(llm, repo)
    respuesta = await agente.responder(mensaje(consulta))
    assert "¿Se refiere a alguna de estas propuestas?" in respuesta.texto
    assert ("otro tipo" in respuesta.texto) is otro_tipo
    assert [o.titulo for o in respuesta.opciones] == [nombre]
    assert (await sesion_de(store)).estado.foco is None
    assert nombre in await agente.reply(mensaje("1"))
    assert (await sesion_de(store)).estado.foco.id == 2
    assert llm.cantidad == 1


async def test_un_saludo_no_consulta_a_la_ia_y_el_menu_es_solo_del_primer_contacto():
    llm = ScriptLLM()
    agente, _, _ = armar(llm)
    primera = await agente.responder(mensaje("hola"))
    assert primera.texto == "Hola. ¿En qué podemos ayudarle?"
    assert primera.opciones == vistas.MENU_INICIAL
    segunda = await agente.responder(mensaje("buen día"))
    assert segunda.opciones == ()
    assert llm.cantidad == 0


async def test_agradecimiento_y_despedida_tienen_su_texto():
    agente, _, _ = armar(ScriptLLM())
    assert "Gracias por escribirnos" in await agente.reply(mensaje("muchas gracias"))
    assert "Hasta luego" in await agente.reply(mensaje("chau"))


async def test_si_el_modelo_pide_algo_que_no_existe_se_dice_que_no_se_entendio():
    agente, _, _ = armar(ScriptLLM(elegir("hacer_magia")))
    r = await agente.responder(mensaje("algo raro"))
    assert r.texto == vistas.TEXTO_NO_ENTENDI
    assert r.opciones == vistas.MENU_INICIAL


async def test_si_los_parametros_no_son_validos_no_se_ejecuta_nada():
    agente, _, _ = armar(ScriptLLM(elegir("buscar_programas", tipo="inventado")), CATALOGO)
    assert (await agente.responder(mensaje("diplomas"))).texto == vistas.TEXTO_NO_ENTENDI


async def test_si_el_sitio_no_responde_se_dice_en_un_texto_fijo():
    class Caido(RepoProgramas):
        async def listar(self):
            raise FuenteNoDisponible("catalogo")

    agente, _, _ = armar(ScriptLLM(elegir("buscar_programas", consulta="x")), Caido())
    assert (await agente.reply(mensaje("diplomas"))) == vistas.TEXTO_SIN_FUENTE


async def test_si_falla_el_proveedor_se_responde_el_mensaje_alternativo():
    class Roto:
        async def generate(self, *args, **kwargs):
            raise RuntimeError("sin red")

    agente, store, _ = armar(Roto(), correo="inscripciones@ejemplo.test")
    r = await agente.responder(mensaje("qué propuestas hay sobre educación"))
    assert r.texto == vistas.texto_fallo_proveedor("inscripciones@ejemplo.test")
    assert "inscripciones@ejemplo.test" in r.texto
    assert r.opciones == vistas.MENU_INICIAL
    assert (await sesion_de(store)).opciones == vistas.MENU_INICIAL
    # El menú sigue funcionando sin IA: elegir «Eventos» no llama al proveedor roto.
    assert "eventos" in (await agente.reply(mensaje("3"))).lower()


async def test_fallo_del_proveedor_sin_correo_configurado_remite_a_inscripciones():
    class Roto:
        async def generate(self, *args, **kwargs):
            raise RuntimeError("sin red")

    agente, _, _ = armar(Roto())
    assert "escriba a Inscripciones" in await agente.reply(mensaje("algo"))


# --- Lo que se guarda --------------------------------------------------------------------


async def test_se_guarda_el_turno_en_texto_plano_y_las_opciones_no_van_al_historial():
    agente, store, _ = armar(ScriptLLM(elegir("buscar_programas", consulta="diploma")), CATALOGO)
    r = await agente.responder(mensaje("qué diplomas tienen?"))
    historial = [(m.role, m.text) for m in (await sesion_de(store)).history]
    assert historial == [("user", "qué diplomas tienen?"), ("assistant", r.texto)]


async def test_se_guarda_un_resumen_de_la_ficha_larga_sin_cambiar_la_respuesta():
    requisitos = "Título universitario y carta de motivación. " * 15
    repo = RepoProgramas(
        [resumen(1, "Diploma en Género", "diploma")],
        ofertas=[oferta(1, "Diploma en Género", "diploma", requisitos_ingreso=requisitos)],
    )
    llm = ScriptLLM(elegir("ficha_programa", programa="Diploma en Género", aspecto="requisitos"))
    agente, store, _ = armar(llm, repo)
    respuesta = await agente.responder(mensaje("requisitos del diploma en género"))
    assert requisitos.strip() in respuesta.texto
    assert (await sesion_de(store)).history[-1].text == (
        "(ficha de «Diploma en Género»: requisitos; inscripción abierta)"
    )


async def test_el_selector_recibe_el_contexto_y_la_fecha_de_hoy():
    from asistente.domain.programas import Categoria, Foco

    llm = ScriptLLM(elegir("fuera_de_alcance"), elegir("fuera_de_alcance"))
    agente, store, _ = armar(llm)
    await agente.responder(mensaje("receta de tortas"))
    siguiente = mensaje("¿y la de pan?")
    foco = Foco(Categoria.OFERTA, 1, "Diploma en Género")
    await agente.responder(replace(siguiente, foco=foco))
    _, sistema, historial = llm.llamadas[1]
    assert sistema == llm.llamadas[0][1]
    assert historial[-1].text.startswith("¿y la de pan?\n")
    assert "Hoy es 2026-11-01." in historial[-1].text
    assert "Programa en foco: «Diploma en Género»" in historial[-1].text
    assert len(historial) == 3  # el pedido anterior, su respuesta y el actual
    assert (await sesion_de(store)).history[-2].text == "¿y la de pan?"


async def test_pedido_abierto_con_referencia_sin_foco_distinto_continua_y_redacta_datos():
    from asistente.domain.programas import Categoria, Foco
    from helpers import interpretar

    foco_genero = Foco(Categoria.OFERTA, 1, "Diploma en Género")
    repo = RepoProgramas(
        [resumen(1, "Diploma en Género", "diploma")],
        [oferta(1, "Diploma en Género", "diploma")],
    )
    llm = ScriptLLM(
        elegir("pedir_informacion", programa="Diploma en Género"),
        interpretar(nombre="Ana", apellido="Pérez", correo="ana@example.com"),
    )
    agente, store, _ = armar(llm, repo)
    await agente.responder(mensaje("quiero precios del diploma en género"))
    msg_con_ref = replace(
        mensaje("Soy Ana Pérez, mi correo es ana@example.com"),
        foco=foco_genero,
        origen="(respondió a la historia de «Diploma en Género»)",
    )
    await agente.responder(msg_con_ref)
    sesion = await sesion_de(store)
    assert sesion.estado.informacion.datos.nombre == "Ana"
    assert sesion.estado.informacion.datos.correo == "ana@example.com"
    assert all("Ana Pérez" not in m.text and "ana@example.com" not in m.text for m in sesion.history)


# --- Concurrencia y utilidades ---------------------------------------------------------------


async def test_mensajes_concurrentes_del_mismo_usuario_no_se_pisan():
    class Lento(ScriptLLM):
        async def generate(self, *args, **kwargs):
            await asyncio.sleep(0.02)
            return await super().generate(*args, **kwargs)

    agente, store, _ = armar(Lento(elegir("fuera_de_alcance"), elegir("fuera_de_alcance")))
    await asyncio.gather(agente.reply(mensaje("consulta A")), agente.reply(mensaje("consulta B")))
    textos = [m.text for m in (await sesion_de(store)).history if m.role == "user"]
    assert textos == ["consulta A", "consulta B"]  # ninguno pisó al otro


async def test_usuarios_distintos_se_procesan_en_paralelo():
    evento = asyncio.Event()
    orden: list[str] = []

    class Espera(ScriptLLM):
        async def generate(self, history, *args, **kwargs):
            usuario = history[-1].text.splitlines()[0]
            orden.append(f"empieza_{usuario}")
            if usuario == "u1":
                await evento.wait()
            else:
                evento.set()
            orden.append(f"termina_{usuario}")
            return await super().generate(history, *args, **kwargs)

    agente, _, _ = armar(Espera(elegir("fuera_de_alcance"), elegir("fuera_de_alcance")))
    await asyncio.gather(
        agente.reply(mensaje("u1", usuario="a")), agente.reply(mensaje("u2", usuario="b"))
    )
    assert orden == ["empieza_u1", "empieza_u2", "termina_u2", "termina_u1"]


def test_trim_history_no_empieza_con_resultado_de_herramienta():
    history = [
        Message(role="user", text="a"),
        Message(role="assistant", tool_calls=(ToolCall("eco", {}),)),
        Message(role="tool"),
        Message(role="assistant", text="b"),
    ]
    assert trim_history(history, 3) == []
    assert trim_history(history, 4) == history


async def test_keyed_lock_limpieza_y_cancelacion():
    from asistente.application.locks import KeyedLock

    locks = KeyedLock()
    async with locks.acquire("k1"):
        assert locks._counts["k1"] == 1
    assert "k1" not in locks._locks and "k1" not in locks._counts

    iniciado = asyncio.Event()

    async def retiene():
        async with locks.acquire("k2"):
            iniciado.set()
            await asyncio.sleep(1)

    t1 = asyncio.create_task(retiene())
    await iniciado.wait()

    async def espera():
        async with locks.acquire("k2"):
            pass

    t2 = asyncio.create_task(espera())
    await asyncio.sleep(0.01)
    assert locks._counts["k2"] == 2
    t2.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t2
    assert locks._counts["k2"] == 1
    t1.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t1
    assert "k2" not in locks._locks


# --- Gemini ------------------------------------------------------------------------------------


def test_gemini_conserva_la_firma_de_razonamiento():
    from google.genai import types

    response = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(name="eco", args={"valor": "x"}),
                            thought_signature=b"firma",
                        )
                    ],
                )
            )
        ]
    )
    reply = _to_reply(response)
    assert reply.tool_calls[0].args == {"valor": "x"}
    content = _to_content(Message(role="assistant", tool_calls=reply.tool_calls))
    assert content.role == "model" and content.parts[0].thought_signature == b"firma"


def test_gemini_devuelve_el_id_de_la_llamada_en_la_respuesta_de_herramienta():
    content = _to_content(
        Message(role="tool", tool_results=(ToolResult("eco", {"valor": "x"}, "call-7"),))
    )
    respuesta = content.parts[0].function_response
    assert (respuesta.name, respuesta.id, respuesta.response) == ("eco", "call-7", {"valor": "x"})


def test_gemini_valida_el_nivel_de_razonamiento():
    from asistente.infrastructure.gemini.client import GeminiClient

    GeminiClient("clave", "modelo", "minimal")
    with pytest.raises(ValueError):
        GeminiClient("clave", "modelo", "enorme")


def test_el_catalogo_expone_una_funcion_por_respuesta_con_sus_parametros():
    agente, _, _ = armar(ScriptLLM())
    specs = {s.name: s for s in agente._catalogo.specs()}
    assert {"saludo", "buscar_programas", "proximas_convocatorias", "ficha_programa", "pedir_informacion",
            "eventos", "preguntas_frecuentes", "convenios", "contacto", "fuera_de_alcance"} == set(specs)
    assert "tipo" in specs["buscar_programas"].parameters["properties"]
    pedir = specs["pedir_informacion"].parameters
    assert "title" not in pedir
    assert set(pedir["properties"]) == {
        "programa", "tipo", "nombre", "apellido", "correo", "pais", "profesion", "nivel_academico",
    }
    assert all("title" not in campo and "default" not in campo for campo in pedir["properties"].values())
    assert "Título universitario" in pedir["properties"]["nivel_academico"]["enum"]
