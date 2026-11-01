"""Raíz de composición: único lugar donde se conectan las piezas concretas."""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from asistente.application.agent import Agent
from asistente.application.guardrails import Limits
from asistente.application.intenciones import ClasificadorIntencion
from asistente.application.llm_respaldo import LLMConRespaldo
from asistente.application.proceso_precios import ProcesoPreciosFlow
from asistente.application.ports import LLMClient, SessionStore
from asistente.application.prompts import SYSTEM_PROMPT
from asistente.application.tools.contacto import DatosDeContactoTool
from asistente.application.tools.eventos import ListarEventosTool
from asistente.application.tools.institucional import ConveniosTool, PreguntasFrecuentesTool
from asistente.application.tools.programas import (
    BuscarConvocatoriasTool,
    BuscarProgramasTool,
    ObtenerProgramaTool,
)
from asistente.application.tools.registry import ToolRegistry
from asistente.application.use_cases.consultas import RegistrarConsultaPrecios
from asistente.application.use_cases.contacto import ObtenerContacto
from asistente.application.use_cases.eventos import ListarEventos
from asistente.application.use_cases.institucional import (
    BuscarPreguntasFrecuentes,
    ListarConvenios,
)
from asistente.application.use_cases.programas import (
    BuscarConvocatorias,
    BuscarProgramas,
    ObtenerPrograma,
)
from asistente.config import Settings
from asistente.domain.ports import RegistroConsultas
from asistente.infrastructure.gemini.client import GeminiClient
from asistente.infrastructure.storage.memory import InMemorySessionStore
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.infrastructure.wordpress.api import WordPressApi
from asistente.infrastructure.wordpress.consultas import (
    SimuladorRegistroConsultas,
    WordPressRegistroConsultas,
)
from asistente.infrastructure.wordpress.eventos import WordPressEventosRepository
from asistente.infrastructure.wordpress.institucional import WordPressInstitucionalRepository
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository


@dataclass(frozen=True)
class Aplicacion:
    agent: Agent
    store: SessionStore
    modo_prueba: bool  # el proceso de precios no registra consultas reales


def build_tools(settings: Settings) -> ToolRegistry:
    zona = ZoneInfo(settings.timezone)
    api = WordPressApi(settings.wordpress_base_url)
    programas = WordPressProgramasRepository(api)
    eventos = WordPressEventosRepository(api, zona)
    institucional = WordPressInstitucionalRepository(api)

    hoy = lambda: datetime.now(zona).date()  # noqa: E731
    ahora = lambda: datetime.now(zona)  # noqa: E731

    return ToolRegistry(
        [
            BuscarProgramasTool(BuscarProgramas(programas)),
            BuscarConvocatoriasTool(BuscarConvocatorias(programas, hoy)),
            ObtenerProgramaTool(ObtenerPrograma(programas, hoy)),
            ListarEventosTool(ListarEventos(eventos, ahora)),
            PreguntasFrecuentesTool(BuscarPreguntasFrecuentes(institucional)),
            ConveniosTool(ListarConvenios(institucional)),
            DatosDeContactoTool(ObtenerContacto(programas, settings.inscripciones_email)),
        ]
    )


def build_store(settings: Settings) -> SessionStore:
    if settings.database_url:
        return SqlSessionStore(settings.database_url)
    return InMemorySessionStore()


def build_llm(settings: Settings) -> LLMClient:
    principal = GeminiClient(
        settings.gemini_api_key, settings.gemini_model, settings.gemini_thinking_level
    )
    if not settings.gemini_fallback_model:
        return principal
    respaldo = GeminiClient(
        settings.gemini_api_key, settings.gemini_fallback_model, settings.gemini_thinking_level
    )
    return LLMConRespaldo(principal, respaldo)


def build_registro(settings: Settings) -> RegistroConsultas:
    if settings.flacso_inquiries_token:
        return WordPressRegistroConsultas(
            settings.wordpress_base_url, settings.flacso_inquiries_token
        )
    return SimuladorRegistroConsultas()


def build_application(
    settings: Settings,
    llm: LLMClient | None = None,
    store: SessionStore | None = None,
    registro: RegistroConsultas | None = None,
) -> Aplicacion:
    store = store or build_store(settings)
    llm = llm or build_llm(settings)
    registro = registro or build_registro(settings)
    agent = Agent(
        llm=llm,
        tools=build_tools(settings),
        store=store,
        system_prompt=SYSTEM_PROMPT,
        limits=Limits(
            max_tool_rounds=settings.max_tool_rounds,
            history_max_messages=settings.history_max_messages,
        ),
        clasificador=ClasificadorIntencion(llm),
        hoy=lambda: datetime.now(ZoneInfo(settings.timezone)).date(),
        precios=ProcesoPreciosFlow(llm, RegistrarConsultaPrecios(registro)),
    )
    return Aplicacion(
        agent=agent,
        store=store,
        modo_prueba=isinstance(registro, SimuladorRegistroConsultas),
    )
