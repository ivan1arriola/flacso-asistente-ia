"""Respuestas con opciones (botones, respuestas rápidas, lista) y su dibujo en consola."""

from datetime import date

from asistente.application.agent import FALLBACK_REPLY
from asistente.application.intenciones import MENU_INICIAL
from asistente.application.llm import LLMReply, ToolCall
from asistente.application.presentacion import (
    MensajeBotones,
    MensajeLista,
    MensajeRespuestasRapidas,
    presentador_de,
)
from asistente.application.respuesta import Opcion, Respuesta, recortar
from asistente.application.tools.programas import BuscarProgramasTool, ObtenerProgramaTool
from asistente.application.use_cases.programas import FichaPrograma
from asistente.domain.consulta_precios import NIVELES
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Cohorte, Foco, Oferta, ResumenPrograma
from asistente.domain.reglas import EstadoInscripcion
from asistente.application.ports import Sesion
from asistente.interfaces.cli import _dibujar

from test_precios import FOCO, DATOS, ScriptLLM, _armar, _continuar, _msg


# --- Modelo -----------------------------------------------------------------------


def test_elegir_una_opcion_equivale_a_escribir_su_valor():
    assert Opcion("Eventos", "¿Qué eventos hay?").texto_al_elegir == "¿Qué eventos hay?"
    assert Opcion("Eventos").texto_al_elegir == "Eventos"


# --- Herramientas -----------------------------------------------------------------


async def test_la_busqueda_ofrece_una_lista_con_el_tipo_como_detalle():
    class Buscar:
        async def ejecutar(self, consulta, categoria=None, tipo=None):
            return [ResumenPrograma(1, "Diploma en Género", "diploma", Categoria.OFERTA, "https://x/1")]

    tool = BuscarProgramasTool(Buscar())  # type: ignore[arg-type]
    r = await tool.run(tool.Input(consulta="género"))
    (opcion,) = r.opciones
    assert (opcion.titulo, opcion.detalle) == ("Diploma en Género", "Diploma")
    assert "Diploma en Género" in opcion.texto_al_elegir
    (mensaje,) = presentador_de("instagram").presentar(Respuesta("Elija", r.opciones))
    assert isinstance(mensaje, MensajeLista)


def _ficha(abierta: bool, url_pre: str = "https://pre/x") -> FichaPrograma:
    cohorte = Cohorte(1, 3, date(2027, 4, 7), None, "planificada", "Virtual", True, abierta, url_pre)
    oferta = Oferta(
        7, "Maestría", "maestria", "https://x/7", "", "", "", None, None, None, "", "", False, (cohorte,)
    )
    return FichaPrograma(oferta, EstadoInscripcion.ABIERTA, cohorte)


async def test_la_ficha_ofrece_enlaces_y_pedir_valores():
    class Obtener:
        def __init__(self, ficha):
            self._ficha = ficha

        async def ejecutar(self, categoria, id):
            return self._ficha

    for abierta, esperado in ((True, ["Ver programa", "Preinscribirme", "Recibir valores"]),
                              (False, ["Ver programa", "Recibir valores"])):
        tool = ObtenerProgramaTool(Obtener(_ficha(abierta)))  # type: ignore[arg-type]
        r = await tool.run(tool.Input(id=7, categoria="oferta"))
        assert [o.titulo for o in r.opciones] == esperado
        assert [o.es_enlace for o in r.opciones][:-1] == [True] * (len(esperado) - 1)


# --- Agente -------------------------------------------------------------------------


async def test_el_primer_saludo_trae_el_menu_y_el_segundo_no():
    llm = ScriptLLM(intenciones=["saludo", "saludo"], respuestas=["Hola", "De nada"])
    agent, _, _ = _armar(llm)
    primera = await agent.responder(_msg("hola"))  # lo resuelve el filtro, sin clasificar
    assert primera.opciones == MENU_INICIAL
    segunda = await agent.responder(_msg("hola otra vez"))
    assert segunda.opciones == ()


async def test_la_confirmacion_ofrece_enviar_corregir_y_cancelar():
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[_continuar(**DATOS)],
        respuestas=["Necesito tus datos.", "¿Confirmás?"],
    )
    agent, store, _ = _armar(llm)
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=FOCO)))
    pedido = await agent.responder(_msg("cuánto cuesta?"))
    assert pedido.opciones == ()  # se piden varios datos a la vez: no hay botones
    resumen = await agent.responder(_msg("mis datos"))
    assert [o.titulo for o in resumen.opciones] == ["Sí, enviar", "Corregir un dato", "Cancelar"]


async def test_si_solo_falta_el_nivel_se_ofrecen_los_cuatro_niveles():
    sin_nivel = {k: v for k, v in DATOS.items() if k != "nivel_academico"}
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[_continuar(**sin_nivel)],
        respuestas=["Necesito tus datos.", "¿Y tu nivel académico?"],
    )
    agent, store, _ = _armar(llm)
    await store.save("consola:u1", Sesion(estado=EstadoConversacion(foco=FOCO)))
    await agent.responder(_msg("cuánto cuesta?"))
    r = await agent.responder(_msg("mis datos"))
    assert [o.texto_al_elegir for o in r.opciones] == list(NIVELES)
    (mensaje,) = presentador_de("instagram").presentar(Respuesta("¿Y su nivel?", r.opciones))
    assert isinstance(mensaje, MensajeRespuestasRapidas)
    assert all(len(o.titulo) <= 20 for o in mensaje.opciones)
    assert [o.valor for o in mensaje.opciones] == list(NIVELES)  # al tocar se envía el nivel completo


async def test_las_opciones_de_una_herramienta_llegan_a_la_respuesta():
    from asistente.application.tools.base import Resultado, Tool
    from asistente.application.tools.registry import ToolRegistry
    from pydantic import BaseModel
    from typing import Any, ClassVar

    class Listar(Tool):
        name: ClassVar[str] = "listar_eventos"
        description: ClassVar[str] = "x"

        class Input(BaseModel):
            pass

        async def run(self, args: Any) -> Resultado:
            return Resultado({"total": 1}, opciones=(Opcion("Charla", url="https://x.org/e"),))

    llm = ScriptLLM(
        intenciones=["eventos"],
        respuestas=[LLMReply(tool_calls=(ToolCall("listar_eventos", {}, "1"),)), "Hay una charla."],
    )
    agent, _, _ = _armar(llm)
    agent._tools = ToolRegistry([Listar()])
    r = await agent.responder(_msg("qué eventos hay"))
    assert r.texto == "Hay una charla."
    assert r.opciones == (Opcion("Charla", url="https://x.org/e"),)


async def test_una_falla_del_proveedor_no_deja_opciones():
    class Roto:
        async def generate(self, *args, **kwargs):
            raise RuntimeError("sin red")

    agent, _, _ = _armar(Roto())  # type: ignore[arg-type]
    assert await agent.responder(_msg("qué abre pronto")) == Respuesta(FALLBACK_REPLY)


# --- Consola ------------------------------------------------------------------------


def test_la_consola_dibuja_una_lista_numerada_y_los_enlaces_aparte(capsys):
    presentador = presentador_de("instagram")
    elegibles = _dibujar(
        presentador.presentar(
            Respuesta(
                "Mirá estas opciones",
                (
                    Opcion("Diploma en Género", detalle="Diploma"),
                    Opcion("Maestría en Educación", detalle="Maestría"),
                    Opcion("Ver sitio", url="https://flacso.edu.uy"),
                ),
            )
        )
    )
    salida = capsys.readouterr().out
    assert "1. Diploma en Género\n     Diploma" in salida
    assert "2. Maestría en Educación" in salida
    assert "Ver sitio: https://flacso.edu.uy" in salida
    assert len(elegibles) == 2  # el enlace no se elige por número


def test_la_consola_dibuja_botones_cortos(capsys):
    _dibujar(presentador_de("consola").presentar(Respuesta("¿Confirmás?", (Opcion("Sí, enviar"), Opcion("Cancelar")))))
    salida = capsys.readouterr().out
    assert "[1] Sí, enviar" in salida and "[2] Cancelar" in salida


async def test_buscar_programas_pregunta_el_tipo_si_hay_varios_y_no_mezcla():
    catalogo = [
        ResumenPrograma(1, "Diploma en Género", "diploma", Categoria.OFERTA, ""),
        ResumenPrograma(2, "Diplomado en Género", "diplomado", Categoria.OFERTA, ""),
        ResumenPrograma(3, "Género y poder", "seminario", Categoria.SEMINARIO, ""),
        ResumenPrograma(4, "Especialización en Género", "especializacion", Categoria.OFERTA, ""),
    ]

    class Buscar:
        async def ejecutar(self, consulta, categoria=None, tipo=None):
            return [p for p in catalogo if tipo is None or p.tipo == tipo]

    tool = BuscarProgramasTool(Buscar())  # type: ignore[arg-type]
    r = await tool.run(tool.Input(consulta="género"))
    assert r.datos["necesita_elegir_tipo"] is True
    assert [o.corto for o in r.opciones] == [
        "Diplomas", "Diplomados", "Especializaciones", "Seminarios"
    ]
    (mensaje,) = presentador_de("instagram").presentar(Respuesta("¿Cuál?", r.opciones))
    assert isinstance(mensaje, MensajeRespuestasRapidas)

    r = await tool.run(tool.Input(consulta="género", tipo="seminario"))
    assert [x["titulo"] for x in r.datos["resultados"]] == ["Género y poder"]
    assert [o.detalle for o in r.opciones] == ["Seminario"]
    r = await tool.run(tool.Input(consulta="género", tipo="especializacion"))
    assert [o.detalle for o in r.opciones] == ["Especialización"]


def test_los_recortes_no_cortan_palabras():
    titulo = "Estudios sobre Varones y Masculinidades en el marco de los Estudios de Género y Diversidad"
    corto = recortar(titulo, 80)
    assert len(corto) <= 80 and corto.endswith("…")
    assert titulo.startswith(corto[:-1])  # corta en el límite de una palabra


# --- Identificar el programa para pedir valores (el caso «género y cambio climático») ---

_CATALOGO_CLIMA = [
    ResumenPrograma(10, "Especialización en Género, Cambio Climático y Desastres", "especializacion", Categoria.OFERTA, ""),
    ResumenPrograma(11, "Aportes de Ecofeminismo al mainstreaming de género en el cambio climático y la gestión del riesgo", "seminario", Categoria.SEMINARIO, ""),
    ResumenPrograma(12, "Cambio Climático y Género", "seminario", Categoria.SEMINARIO, ""),
    ResumenPrograma(13, "Género y poder", "seminario", Categoria.SEMINARIO, ""),
]


class _RepoClima:
    async def listar(self):
        return _CATALOGO_CLIMA


async def test_un_titulo_completo_encuentra_ese_programa_y_no_los_que_lo_mencionan():
    from asistente.application.use_cases.programas import BuscarProgramas

    buscar = BuscarProgramas(_RepoClima())  # type: ignore[arg-type]
    r = await buscar.ejecutar("Quiero más información de «Cambio Climático y Género»")
    assert [p.id for p in r] == [12]
    # Sin título completo se sigue buscando por palabras.
    assert {p.id for p in await buscar.ejecutar("cambio climatico")} == {10, 11, 12}


async def test_elegir_programa_para_valores_pregunta_el_tipo_sin_llamar_al_modelo_otra_vez():
    from asistente.application.tools.registry import ToolRegistry
    from asistente.application.use_cases.programas import BuscarProgramas
    from asistente.domain.consulta_precios import EtapaPrecios

    busqueda = ToolCall("buscar_programas", {"consulta": "genero y cambio climatico"}, "1")
    llm = ScriptLLM(
        intenciones=["precios"],
        interpretaciones=[_continuar(), _continuar()],
        respuestas=[
            LLMReply(tool_calls=(busqueda,)),  # turno 1: la herramienta pide el tipo y responde sola
            LLMReply(tool_calls=(ToolCall("buscar_programas", {"consulta": "genero y cambio climatico", "tipo": "seminario"}, "2"),)),
            "Elija cuál le interesa.",  # turno 2: lista de seminarios
            LLMReply(tool_calls=(ToolCall("buscar_programas", {"consulta": "Quiero más información de «Cambio Climático y Género»"}, "3"),)),
            LLMReply(tool_calls=(ToolCall("obtener_programa", {"id": 12}, "4"),)),
            "Para Cambio Climático y Género necesito sus datos.",  # turno 3
        ],
    )
    agent, store, _ = _armar(llm)
    from test_precios import ObtenerProgramaFalso

    agent._tools = ToolRegistry(
        [BuscarProgramasTool(BuscarProgramas(_RepoClima())), ObtenerProgramaFalso()]  # type: ignore[arg-type]
    )

    r1 = await agent.responder(_msg("quiero los valores de género y cambio climático"))
    assert r1.texto == "Encontramos propuestas de más de un tipo. ¿Cuál le interesa?"
    assert [o.corto for o in r1.opciones] == ["Especializaciones", "Seminarios"]
    assert len(llm.systems) == 1  # una sola llamada de redacción: la pregunta no pasó por el modelo
    assert (await store.load("consola:u1")).estado.precios.etapa is EtapaPrecios.ELIGIENDO_PROGRAMA

    r2 = await agent.responder(_msg(r1.opciones[1].texto_al_elegir))
    assert r2.texto == "Elija cuál le interesa."
    assert [o.titulo[:20] for o in r2.opciones] == ["Aportes de Ecofemini", "Cambio Climático y G"]
    assert all(o.detalle == "Seminario" for o in r2.opciones)

    r3 = await agent.responder(_msg(r2.opciones[1].texto_al_elegir))
    assert "necesito sus datos" in r3.texto
    assert (await store.load("consola:u1")).estado.precios.etapa is EtapaPrecios.RECOPILANDO

