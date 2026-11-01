"""Raíz de composición: único lugar donde se conectan las piezas concretas."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from asistente.application.agent import Agent
from asistente.application.guardrails import Limits
from asistente.application.llm_respaldo import LLMConRespaldo
from asistente.application.ports import LLMClient, SessionStore
from asistente.application.proceso_informacion import ProcesoInformacionFlow
from asistente.application.respuestas.base import Catalogo
from asistente.application.respuestas.institucional import (
    PlantillaContacto,
    PlantillaConvenios,
    PlantillaEventos,
    PlantillaPreguntasFrecuentes,
)
from asistente.application.respuestas.informacion import PlantillaPedirInformacion
from asistente.application.respuestas.programas import (
    PlantillaBuscarProgramas,
    PlantillaFichaPrograma,
    PlantillaProximasConvocatorias,
)
from asistente.application.respuestas.saludo import (
    FALLO,
    NO_ENTENDI,
    SIN_FUENTE,
    PlantillaFueraDeAlcance,
    PlantillaSaludo,
)
from asistente.application.selector import Selector
from asistente.application.use_cases.consultas import RegistrarConsultaInformacion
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
    ResolverPrograma,
)
from asistente.config import Settings
from asistente.domain.ports import (
    EventosRepository,
    InstitucionalRepository,
    ProgramasRepository,
    RegistroConsultas,
)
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
    modo_prueba: bool  # el proceso de más información no registra consultas reales


def ensamblar_catalogo(
    programas: ProgramasRepository,
    eventos: EventosRepository,
    institucional: InstitucionalRepository,
    llm: LLMClient,
    registro: RegistroConsultas,
    hoy: Callable[[], date],
    ahora: Callable[[], datetime],
    correo: str,
) -> tuple[Catalogo, ProcesoInformacionFlow]:
    """Las respuestas que el asistente puede dar y el proceso de pedir más información."""
    buscar = BuscarProgramas(programas)
    resolver = ResolverPrograma(buscar)
    obtener = ObtenerPrograma(programas, hoy)
    flujo = ProcesoInformacionFlow(llm, RegistrarConsultaInformacion(registro), resolver, obtener, correo)

    catalogo = Catalogo(
        [
            PlantillaSaludo(),
            PlantillaBuscarProgramas(buscar),
            PlantillaProximasConvocatorias(BuscarConvocatorias(programas, hoy)),
            PlantillaFichaPrograma(resolver, obtener, correo),
            PlantillaPedirInformacion(flujo),
            PlantillaEventos(ListarEventos(eventos, ahora)),
            PlantillaPreguntasFrecuentes(BuscarPreguntasFrecuentes(institucional), correo),
            PlantillaConvenios(ListarConvenios(institucional), correo),
            PlantillaContacto(resolver, ObtenerContacto(programas, correo)),
            PlantillaFueraDeAlcance(),
        ],
        no_entendi=NO_ENTENDI,
        sin_fuente=SIN_FUENTE,
        fallo=FALLO,
    )
    return catalogo, flujo


def build_catalogo(
    settings: Settings, llm: LLMClient, registro: RegistroConsultas
) -> tuple[Catalogo, ProcesoInformacionFlow]:
    zona = ZoneInfo(settings.timezone)
    api = WordPressApi(settings.wordpress_base_url)
    return ensamblar_catalogo(
        WordPressProgramasRepository(api),
        WordPressEventosRepository(api, zona),
        WordPressInstitucionalRepository(api),
        llm,
        registro,
        hoy=lambda: datetime.now(zona).date(),
        ahora=lambda: datetime.now(zona),
        correo=settings.inscripciones_email,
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
    catalogo, flujo = build_catalogo(settings, llm, registro)
    agent = Agent(
        store=store,
        catalogo=catalogo,
        selector=Selector(llm, catalogo),
        informacion=flujo,
        limits=Limits(history_max_messages=settings.history_max_messages),
        hoy=lambda: datetime.now(ZoneInfo(settings.timezone)).date(),
    )
    return Aplicacion(
        agent=agent,
        store=store,
        modo_prueba=isinstance(registro, SimuladorRegistroConsultas),
    )
