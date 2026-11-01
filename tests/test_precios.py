"""Intenciones y proceso «pedir precios», con un modelo guionado y sin red."""

import json
from typing import Any, ClassVar

import httpx
import pytest
from pydantic import BaseModel

from asistente.application.agent import FALLBACK_REPLY, Agent
from asistente.application.guardrails import Limits
from asistente.application.intenciones import ClasificadorIntencion
from asistente.application.llm import LLMReply, Message, ToolCall, ToolSpec
from asistente.application.messages import IncomingMessage
from asistente.application.ports import Sesion
from asistente.application.proceso_precios import ProcesoPreciosFlow
from asistente.application.tools.base import Resultado, Tool
from asistente.application.tools.registry import ToolRegistry
from asistente.application.use_cases.consultas import RegistrarConsultaPrecios
from asistente.domain.consulta_precios import (
    ConsultaPrecios,
    DatosContacto,
    EtapaPrecios,
    ProcesoPrecios,
    ResultadoRegistro,
    aplicar,
)
from asistente.domain.conversacion import EstadoConversacion, ProgramaConsultado
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.storage.memory import InMemorySessionStore
from asistente.infrastructure.storage.serialization import a_dict, desde_dict
from asistente.infrastructure.wordpress.consultas import (
    SimuladorRegistroConsultas,
    WordPressRegistroConsultas,
)

FOCO = Foco(Categoria.OFERTA, 17, "Maestría en Género")
DATOS = {
    "nombre": "Lucía",
    "apellido": "Pérez",
    "correo": "Lucia@Example.org",
    "pais": "chile",
    "profesion": "Psicóloga",
    "nivel_academico": "Título universitario",
}


class ScriptLLM:
    """Atiende clasificaciones, interpretaciones y respuestas desde guiones separados."""

    def __init__(self, intenciones=(), interpretaciones=(), respuestas=()) -> None:
        self._i = iter(intenciones)
        self._p = iter(interpretaciones)
        self._r = iter(respuestas)
        self.systems: list[str] = []

    async def generate(
        self,
        history: list[Message],
        system_prompt: str,
        tools: list[ToolSpec],
        forzar_herramienta: str | None = None,
    ) -> LLMReply:
        if forzar_herramienta == "clasificar_intencion":
            return LLMReply(tool_calls=(ToolCall(forzar_herramienta, {"intencion": next(self._i)}),))
        if forzar_herramienta == "actualizar_consulta":
            return LLMReply(tool_calls=(ToolCall(forzar_herramienta, next(self._p)),))
        self.systems.append(system_prompt)
        reply = next(self._r)
        return reply if isinstance(reply, LLMReply) else LLMReply(text=reply)


class ObtenerProgramaFalso(Tool):
    name: ClassVar[str] = "obtener_programa"
    description: ClassVar[str] = "Fija el programa."

    class Input(BaseModel):
        id: int

    async def run(self, args: Any) -> Resultado:
        return Resultado({"titulo": FOCO.nombre}, (ProgramaConsultado(FOCO),))


class RegistroFalso:
    def __init__(self, estado: str = "registrada") -> None:
        self.estado = estado
        self.consultas: list[ConsultaPrecios] = []

    async def registrar(self, consulta: ConsultaPrecios) -> ResultadoRegistro:
        self.consultas.append(consulta)
        return ResultadoRegistro(self.estado)  # type: ignore[arg-type]


def _armar(llm: ScriptLLM, registro: RegistroFalso | None = None):
    registro = registro or RegistroFalso()
    store = InMemorySessionStore()
    agent = Agent(
        llm,
        ToolRegistry([ObtenerProgramaFalso()]),
        store,
        "prompt",
        Limits(),
        clasificador=ClasificadorIntencion(llm),
        precios=ProcesoPreciosFlow(llm, RegistrarConsultaPrecios(registro)),
    )
    return agent, store, registro


def _msg(texto: str) -> IncomingMessage:
    return IncomingMessage(channel="consola", user_id="u1", text=texto)


def _continuar(**datos: str) -> dict[str, str]:
    return {"accion": "continuar", **datos}


async def _sesion(store: InMemorySessionStore) -> Sesion:
    return await store.load("consola:u1")


# --- Intenciones ---------------------------------------------------------------


async def test_la_intencion_limita_las_herramientas():
    llm = ScriptLLM(
        intenciones=["eventos"],
        respuestas=[LLMReply(tool_calls=(ToolCall("obtener_programa", {"id": 1}, "1"),)), "ok"],
    )
    agent, store, _ = _armar(llm)
    assert await agent.reply(_msg("qué charlas hay")) == "ok"
    resultado = (await _sesion(store)).history[2].tool_results[0].data
    assert resultado == {"error": "Herramienta desconocida: obtener_programa"}


async def test_intencion_invalida_cae_en_fuera_de_alcance():
    llm = ScriptLLM(intenciones=["inventada"], respuestas=["Solo puedo ayudar con FLACSO."])
    agent, _, _ = _armar(llm)
    await agent.reply(_msg("receta de tortas"))
    assert "solo podés ayudar con consultas de FLACSO" in llm.systems[0]


async def test_la_directiva_de_la_ruta_llega_al_modelo():
    llm = ScriptLLM(intenciones=["saludo"], respuestas=["Hola"])
    agent, _, _ = _armar(llm)
    await agent.reply(_msg("hola"))
    assert "Instrucción del turno: Respondé en una o dos oraciones" in llm.systems[0]


# --- Proceso de precios ----------------------------------------------------------


async def test_precios_sin_programa_lo_busca_y_pasa_a_pedir_datos():
    llm = ScriptLLM(
        intenciones=["precios"],
        respuestas=[
            LLMReply(tool_calls=(ToolCall("obtener_programa", {"id": 17}, "1"),)),
            "Para la Maestría en Género necesito tus datos.",
        ],
    )
    agent, store, registro = _armar(llm)
    await agent.reply(_msg("cuánto sale la maestría en género?"))
    proceso = (await _sesion(store)).estado.precios
    assert proceso.etapa is EtapaPrecios.RECOPILANDO
    assert proceso.programa == FOCO
    assert not registro.consultas


async def test_flujo_completo_registra_una_vez_y_no_deja_datos_personales_en_el_historial():
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[
            _continuar(**DATOS),
            {"accion": "confirmar"},
        ],
        respuestas=["Necesito tus datos.", "¿Confirmás estos datos?", "Listo, te llegan por correo."],
    )
    agent, store, registro = _armar(llm)
    sesion = Sesion(estado=EstadoConversacion(foco=FOCO))
    await store.save("consola:u1", sesion)

    await agent.reply(_msg("cuánto cuesta?"))
    assert (await _sesion(store)).estado.precios.etapa is EtapaPrecios.RECOPILANDO

    await agent.reply(_msg("Soy Lucía Pérez, Lucia@Example.org, de Chile, psicóloga, título"))
    assert (await _sesion(store)).estado.precios.etapa is EtapaPrecios.CONFIRMANDO
    assert not registro.consultas  # todavía no confirmó
    assert "Correo electrónico: lucia@example.org" in llm.systems[1]

    assert await agent.reply(_msg("sí")) == "Listo, te llegan por correo."
    assert len(registro.consultas) == 1
    consulta = registro.consultas[0]
    assert consulta.programa == FOCO
    assert consulta.datos.correo == "lucia@example.org"
    assert consulta.datos.pais == "Chile"
    assert consulta.event_id.startswith("metabot-") and len(consulta.event_id) == 72
    assert consulta.canal == "consola"

    final = await _sesion(store)
    assert final.estado.precios is None
    textos = " ".join(m.text for m in final.history)
    assert "example.org" not in textos and "Pérez" not in textos


async def test_dato_invalido_se_vuelve_a_pedir():
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[_continuar(**{**DATOS, "correo": "no-es-un-correo"})],
        respuestas=["Necesito tus datos.", "Ese correo no parece válido."],
    )
    agent, store, _ = _armar(llm)
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=FOCO)))
    await agent.reply(_msg("precio?"))
    await agent.reply(_msg("mis datos"))
    proceso = (await _sesion(store)).estado.precios
    assert proceso.etapa is EtapaPrecios.RECOPILANDO
    assert proceso.datos.faltantes() == ["correo"]
    assert "No sirvieron estos datos" in llm.systems[1]


async def test_confirmar_antes_de_tiempo_no_registra():
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[{"accion": "confirmar"}],
        respuestas=["Necesito tus datos.", "Faltan datos."],
    )
    agent, store, registro = _armar(llm)
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=FOCO)))
    await agent.reply(_msg("precio?"))
    await agent.reply(_msg("sí, dale"))
    assert not registro.consultas
    assert (await _sesion(store)).estado.precios.etapa is EtapaPrecios.RECOPILANDO


async def test_cancelar_cierra_el_proceso_sin_registrar():
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[{"accion": "cancelar"}],
        respuestas=["Necesito tus datos.", "Listo, no se envió nada."],
    )
    agent, store, registro = _armar(llm)
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=FOCO)))
    await agent.reply(_msg("precio?"))
    await agent.reply(_msg("mejor no"))
    assert (await _sesion(store)).estado.precios is None
    assert not registro.consultas


async def test_otra_consulta_se_atiende_y_el_proceso_sigue_abierto():
    llm = ScriptLLM(
        intenciones=["precios", "eventos"],
        interpretaciones=[{"accion": "otra_consulta"}],
        respuestas=["Necesito tus datos.", "Hay una charla el viernes."],
    )
    agent, store, _ = _armar(llm)
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=FOCO)))
    await agent.reply(_msg("precio?"))
    assert await agent.reply(_msg("y qué eventos hay?")) == "Hay una charla el viernes."
    assert (await _sesion(store)).estado.precios.etapa is EtapaPrecios.RECOPILANDO


async def test_si_el_registro_falla_no_se_cierra_ni_se_dice_que_se_envio():
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[_continuar(**DATOS), {"accion": "confirmar"}],
        respuestas=["Datos?", "Confirmás?", "No pude registrarla."],
    )
    agent, store, registro = _armar(llm, RegistroFalso("no_disponible"))
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=FOCO)))
    for texto in ("precio?", "mis datos", "sí"):
        await agent.reply(_msg(texto))
    assert (await _sesion(store)).estado.precios.etapa is EtapaPrecios.CONFIRMANDO
    assert "No digas que se envió" in llm.systems[2]


async def test_modo_prueba_lo_aclara_y_no_deja_proceso():
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[_continuar(**DATOS), {"accion": "confirmar"}],
        respuestas=["Datos?", "Confirmás?", "Es una prueba."],
    )
    simulador = SimuladorRegistroConsultas()
    agent, store, _ = _armar(llm, simulador)  # type: ignore[arg-type]
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=FOCO)))
    for texto in ("precio?", "mis datos", "sí"):
        await agent.reply(_msg(texto))
    assert "MODO PRUEBA" in llm.systems[2]
    assert len(simulador.simuladas) == 1
    assert (await _sesion(store)).estado.precios is None


async def test_si_falla_el_modelo_se_responde_el_fallback():
    class Roto:
        async def generate(self, *args: Any, **kwargs: Any) -> LLMReply:
            raise RuntimeError("sin red")

    agent, _, _ = _armar(Roto())  # type: ignore[arg-type]
    assert await agent.reply(_msg("hola")) == FALLBACK_REPLY


# --- Dominio ----------------------------------------------------------------------


def test_validaciones_del_formulario():
    datos, rechazados = aplicar(
        DatosContacto(),
        {**DATOS, "nombre": "A", "nivel_academico": "Doctorado inventado", "pais": " españa "},
    )
    assert set(rechazados) == {"nombre", "nivel_academico"}
    assert datos.pais == "españa"
    assert datos.correo == "lucia@example.org"
    assert datos.faltantes() == ["nombre", "nivel_academico"]


# --- Serialización ------------------------------------------------------------------


def test_la_sesion_con_proceso_de_precios_se_guarda_y_se_lee():
    estado = EstadoConversacion(
        foco=FOCO,
        precios=ProcesoPrecios(EtapaPrecios.CONFIRMANDO, DatosContacto(nombre="Lucía"), FOCO),
    )
    ida_y_vuelta = desde_dict(json.loads(json.dumps(a_dict(Sesion(estado=estado)))))
    assert ida_y_vuelta.estado == estado


def test_una_sesion_guardada_en_v1_se_sigue_leyendo():
    viejo = {"v": 1, "estado": {"etapa": "inicio", "foco": None}, "history": []}
    assert desde_dict(viejo).estado.precios is None


# --- Registro en WordPress ------------------------------------------------------------


def _consulta() -> ConsultaPrecios:
    return ConsultaPrecios(
        "metabot-" + "a" * 64, "consola", FOCO, DatosContacto(**{**DATOS, "correo": "l@e.org"}), "msg"
    )


def _registro(handler) -> WordPressRegistroConsultas:
    http = httpx.AsyncClient(base_url="https://x.test", transport=httpx.MockTransport(handler))
    return WordPressRegistroConsultas("https://x.test", "t" * 40, http)


async def test_el_registro_envia_el_payload_del_puente_con_token():
    vistos = []

    def handler(request: httpx.Request) -> httpx.Response:
        vistos.append(request)
        return httpx.Response(200, json={"ok": True, "consultaId": "c1", "duplicate": False})

    resultado = await _registro(handler).registrar(_consulta())
    assert resultado.estado == "registrada"
    request = vistos[0]
    assert request.url.path == "/wp-json/flacso/v1/chatbot/consultas"
    assert request.headers["authorization"] == "Bearer " + "t" * 40
    cuerpo = json.loads(request.content)
    assert cuerpo["academic"] == {"kind": "offer", "id": 17}
    assert cuerpo["channel"] == "consola"
    assert cuerpo["country"] == "chile" and cuerpo["educationLevel"] == "Título universitario"


@pytest.mark.parametrize(
    ("respuesta", "esperado"),
    [
        (httpx.Response(200, json={"ok": True, "duplicate": True}), "duplicada"),
        (httpx.Response(422, json={"ok": False, "code": "invalid_fields"}), "rechazada"),
        (httpx.Response(503, json={"ok": False}), "no_disponible"),
        (httpx.Response(200, text="<html>"), "no_disponible"),
    ],
)
async def test_el_registro_traduce_la_respuesta(respuesta, esperado):
    resultado = await _registro(lambda request: respuesta).registrar(_consulta())
    assert resultado.estado == esperado


async def test_el_registro_sin_conexion_no_lanza():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("caído")

    assert (await _registro(handler).registrar(_consulta())).estado == "no_disponible"


def test_el_token_corto_se_rechaza():
    with pytest.raises(ValueError):
        WordPressRegistroConsultas("https://x.test", "corto")


async def test_la_respuesta_llega_y_se_guarda_en_texto_plano():
    llm = ScriptLLM(intenciones=["eventos"], respuestas=["**Hay charla.** Más info: [agenda](https://x.org/a)"])
    agent, store, _ = _armar(llm)
    respuesta = await agent.reply(_msg("qué eventos hay"))
    assert respuesta == "Hay charla. Más info: agenda: https://x.org/a"
    assert (await _sesion(store)).history[-1].text == respuesta


# --- Carta con UTM ------------------------------------------------------------------

OFERTA_ABIERTA = Foco(
    Categoria.OFERTA, 17, "Maestría en Género", "https://flacso.edu.uy/formacion/maestrias/genero/", True
)


async def _enviar_consulta(foco: Foco, registro: RegistroFalso | None = None):
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[_continuar(**DATOS), {"accion": "confirmar"}],
        respuestas=["Datos?", "Confirmás?", "Listo, te llegan por correo."],
    )
    agent, store, registro = _armar(llm, registro)
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=foco)))
    await agent.responder(_msg("precio?"))
    await agent.responder(_msg("mis datos"))
    return await agent.responder(_msg("sí")), llm, store


async def test_oferta_abierta_muestra_la_carta_con_utm_ademas_del_correo():
    respuesta, llm, store = await _enviar_consulta(OFERTA_ABIERTA)
    esperado = (
        "https://flacso.edu.uy/formacion/maestrias/genero/carta"
        "?utm_source=consola&utm_medium=dm&utm_campaign=asistente_ia&utm_content=carta"
    )
    assert respuesta.texto == f"Listo, te llegan por correo.\n\nCarta del programa: {esperado}"
    assert [(o.titulo, o.url) for o in respuesta.opciones] == [("Ver carta", esperado)]
    assert "no escribas ni inventes enlaces" in llm.systems[2]
    # El enlace no queda en el historial guardado.
    assert "utm_source" not in " ".join(m.text for m in (await store.load("consola:u1")).history)


async def test_sin_inscripcion_abierta_o_en_un_seminario_no_hay_carta():
    cerrada = Foco(Categoria.OFERTA, 17, "Maestría", "https://flacso.edu.uy/m/", False)
    seminario = Foco(Categoria.SEMINARIO, 5, "Seminario", "https://flacso.edu.uy/s/", True)
    for foco in (cerrada, seminario):
        respuesta, llm, _ = await _enviar_consulta(foco)
        assert respuesta.texto == "Listo, te llegan por correo."
        assert respuesta.opciones == ()
        assert "carta" not in llm.systems[2]


async def test_si_el_registro_falla_no_se_muestra_la_carta():
    respuesta, _, _ = await _enviar_consulta(OFERTA_ABIERTA, RegistroFalso("no_disponible"))
    assert "carta" not in respuesta.texto.lower()
    assert respuesta.opciones == ()


def test_la_carta_conserva_los_parametros_que_ya_tenia_la_url():
    from asistente.domain.consulta_precios import carta_con_utm

    url = carta_con_utm("https://x.org/p/?lang=es", "instagram")
    assert url.startswith("https://x.org/p/carta?lang=es&utm_source=instagram&utm_medium=dm")


def test_el_foco_con_url_e_inscripcion_se_guarda_y_se_lee():
    estado = EstadoConversacion(foco=OFERTA_ABIERTA)
    assert desde_dict(json.loads(json.dumps(a_dict(Sesion(estado=estado))))).estado == estado
    viejo = {"v": 2, "estado": {"etapa": "en_programa", "foco": {"categoria": "oferta", "id": 1, "nombre": "X"}}, "history": []}
    assert desde_dict(viejo).estado.foco == Foco(Categoria.OFERTA, 1, "X")  # sin url ni estado

