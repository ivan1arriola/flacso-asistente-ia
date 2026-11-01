"""Raíz de composición: único lugar donde se conectan las piezas concretas."""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from asistente.application.agent import Agent
from asistente.application.guardrails import Limits
from asistente.application.ports import LLMClient, SessionStore
from asistente.application.prompts import SYSTEM_PROMPT
from asistente.application.tools.contacto import DatosDeContactoTool
from asistente.application.tools.eventos import ListarEventosTool
from asistente.application.tools.institucional import ConveniosTool, PreguntasFrecuentesTool
from asistente.application.tools.programas import BuscarProgramasTool, ObtenerProgramaTool
from asistente.application.tools.registry import ToolRegistry
from asistente.application.use_cases.contacto import ObtenerContacto
from asistente.application.use_cases.eventos import ListarEventos
from asistente.application.use_cases.institucional import (
    BuscarPreguntasFrecuentes,
    ListarConvenios,
)
from asistente.application.use_cases.programas import BuscarProgramas, ObtenerPrograma
from asistente.config import Settings
from asistente.infrastructure.gemini.client import GeminiClient
from asistente.infrastructure.storage.memory import InMemorySessionStore
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.infrastructure.wordpress.api import WordPressApi
from asistente.infrastructure.wordpress.eventos import WordPressEventosRepository
from asistente.infrastructure.wordpress.institucional import WordPressInstitucionalRepository
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository


@dataclass(frozen=True)
class Aplicacion:
    agent: Agent
    store: SessionStore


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


def build_application(
    settings: Settings, llm: LLMClient | None = None, store: SessionStore | None = None
) -> Aplicacion:
    store = store or build_store(settings)
    agent = Agent(
        llm=llm or GeminiClient(settings.gemini_api_key, settings.gemini_model),
        tools=build_tools(settings),
        store=store,
        system_prompt=SYSTEM_PROMPT,
        limits=Limits(
            max_tool_rounds=settings.max_tool_rounds,
            history_max_messages=settings.history_max_messages,
        ),
    )
    return Aplicacion(agent=agent, store=store)
