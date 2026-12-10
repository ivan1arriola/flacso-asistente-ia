"""Raíz de composición: único lugar donde se conectan las piezas concretas."""

import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from asistente.application.agent import Agent
from asistente.application.guardrails import Limits
from asistente.application.llm_respaldo import LLMConRespaldo
from asistente.application.ports import LLMClient, SessionStore
from asistente.application.proceso_informacion import ProcesoInformacionFlow
from asistente.application.redactor import Redactor
from asistente.application.respuestas.base import Catalogo
from asistente.application.respuestas.informacion import PlantillaPedirInformacion
from asistente.application.respuestas.institucional import (
    PlantillaContacto,
    PlantillaConvenios,
    PlantillaEventos,
    PlantillaVinculosPublicacion,
    PlantillaPreguntasFrecuentes,
)
from asistente.application.respuestas.programas import (
    PlantillaBuscarProgramas,
    PlantillaElegirPrograma,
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
from asistente.application.retencion import (
    PoliticaRetencion,
    PurgarSesionesVencidas,
    TareaPurgaPeriodica,
)
from asistente.application.salud_ia import LLMVigilado, SaludIA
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

log = logging.getLogger(__name__)


async def _cerrar_recurso(recurso: Any, cerrados: set[int]) -> None:
    if recurso is None or id(recurso) in cerrados:
        return
    cerrados.add(id(recurso))
    cerrar = getattr(recurso, "close", None) or getattr(recurso, "aclose", None)
    if not callable(cerrar):
        return
    try:
        resultado = cerrar()
        if inspect.isawaitable(resultado):
            await resultado
    except Exception as exc:
        log.warning(
            "Error al cerrar recurso %s (%s)",
            type(recurso).__name__,
            type(exc).__name__,
        )


@dataclass(frozen=True)
class Aplicacion:
    agent: Agent
    store: SessionStore
    modo_prueba: bool  # el proceso de más información no registra consultas reales
    salud: SaludIA | None = None  # estado de Gemini; None si el cliente de IA se inyectó desde afuera
    api: WordPressApi | None = None  # cliente de WordPress; Meta y el panel lo comparten
    _recursos: tuple[Any, ...] = field(default=(), repr=False, compare=False)
    _cerrados: set[int] = field(default_factory=set, repr=False, compare=False)

    async def start(self) -> None:
        """Inicia tareas de aplicación dentro del loop que también las cerrará."""
        if self._cerrados:
            raise RuntimeError("La aplicación está cerrada.")
        for recurso in self._recursos:
            if isinstance(recurso, TareaPurgaPeriodica):
                recurso.iniciar()

    async def close(self) -> None:
        """Cierra de forma coordinada e idempotente clientes de IA, HTTP y almacén."""
        selector = getattr(self.agent, "_selector", None)
        info = getattr(self.agent, "_informacion", None)
        registrar = getattr(info, "_registrar", None)
        candidatos = (
            *self._recursos,
            getattr(selector, "_llm", None),
            getattr(info, "_llm", None),
            getattr(registrar, "_registro", None),
            self.store,
        )
        for recurso in candidatos:
            await _cerrar_recurso(recurso, self._cerrados)

    async def __aenter__(self) -> "Aplicacion":
        try:
            await self.start()
        except BaseException:
            await self.close()
            raise
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()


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
    ficha = PlantillaFichaPrograma(resolver, obtener, correo)
    flujo = ProcesoInformacionFlow(llm, RegistrarConsultaInformacion(registro), resolver, obtener, correo)

    elegir = PlantillaElegirPrograma(resolver)
    listar_eventos = ListarEventos(eventos, ahora)
    plantilla_eventos = PlantillaEventos(listar_eventos)

    catalogo = Catalogo(
        [
            PlantillaSaludo(),
            PlantillaBuscarProgramas(buscar, correo),
            PlantillaProximasConvocatorias(BuscarConvocatorias(programas, hoy)),
            ficha,
            elegir,
            PlantillaPedirInformacion(flujo),
            plantilla_eventos,
            PlantillaVinculosPublicacion(elegir, plantilla_eventos, listar_eventos),
            PlantillaPreguntasFrecuentes(BuscarPreguntasFrecuentes(institucional), ficha, correo),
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
    settings: Settings,
    llm: LLMClient,
    registro: RegistroConsultas,
    api: WordPressApi | None = None,
) -> tuple[Catalogo, ProcesoInformacionFlow]:
    zona = ZoneInfo(settings.timezone)
    api = api or WordPressApi(settings.wordpress_base_url, database_url=settings.database_url)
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


def build_politica_retencion(settings: Settings) -> PoliticaRetencion:
    return PoliticaRetencion(
        expiracion_habilitada=settings.retention_expiration_enabled,
        ttl_opciones=timedelta(seconds=settings.session_options_ttl_seconds),
        ttl_confirmacion=timedelta(seconds=settings.session_confirmation_ttl_seconds),
        ttl_pedido_pendiente=timedelta(seconds=settings.session_pending_order_ttl_seconds),
        ttl_inactividad_sesion=timedelta(seconds=settings.session_idle_ttl_seconds),
        ttl_conciliacion_incierto=timedelta(
            seconds=settings.session_uncertain_reconciliation_ttl_seconds
        ),
        ttl_retencion_bd=timedelta(days=settings.session_retention_days),
    )


def build_limits(settings: Settings) -> Limits:
    return Limits(
        history_max_messages=settings.history_max_messages,
        ventana_frecuencia_segundos=settings.rate_limit_window_seconds,
        max_mensajes_por_ventana=settings.rate_limit_max_messages if settings.rate_limit_enabled else 0,
        margen_pedido_activo=settings.rate_limit_active_order_margin,
        max_llamadas_ia_globales_por_ventana=(
            settings.rate_limit_global_max_llm_calls if settings.rate_limit_enabled else 0
        ),
        max_en_espera_por_sesion=(
            settings.rate_limit_max_queued_per_session if settings.rate_limit_enabled else 0
        ),
    )


def build_store(
    settings: Settings, politica: PoliticaRetencion | None = None
) -> SessionStore:
    politica = politica or build_politica_retencion(settings)
    if settings.database_url:
        return SqlSessionStore(settings.database_url, politica=politica)
    return InMemorySessionStore(politica=politica)


def build_llm(settings: Settings, salud: SaludIA | None = None) -> LLMClient:
    llm = _build_llm(settings)
    return LLMVigilado(llm, salud) if salud is not None else llm


def _build_llm(settings: Settings) -> LLMClient:
    principal = GeminiClient(
        settings.gemini_api_key.get_secret_value(), settings.gemini_model, settings.gemini_thinking_level
    )
    if not settings.gemini_fallback_model:
        return principal
    respaldo = GeminiClient(
        settings.gemini_api_key.get_secret_value(), settings.gemini_fallback_model, settings.gemini_thinking_level
    )
    return LLMConRespaldo(principal, respaldo)


def build_registro(settings: Settings) -> RegistroConsultas:
    if token := settings.flacso_inquiries_token.get_secret_value():
        return WordPressRegistroConsultas(settings.wordpress_base_url, token)
    return SimuladorRegistroConsultas()


def build_application(
    settings: Settings,
    llm: LLMClient | None = None,
    store: SessionStore | None = None,
    registro: RegistroConsultas | None = None,
    api: WordPressApi | None = None,
) -> Aplicacion:
    politica = build_politica_retencion(settings)
    store = store or build_store(settings, politica=politica)
    salud = SaludIA() if llm is None else None
    llm = llm or build_llm(settings, salud)
    registro = registro or build_registro(settings)
    api = api or WordPressApi(settings.wordpress_base_url, database_url=settings.database_url)
    catalogo, flujo = build_catalogo(settings, llm, registro, api=api)
    tarea_purga: TareaPurgaPeriodica | None = None
    if settings.retention_purge_enabled:
        purgador = PurgarSesionesVencidas(store, politica)
        tarea_purga = TareaPurgaPeriodica(
            purgador, intervalo_segundos=settings.retention_purge_interval_seconds
        )

    agent = Agent(
        store=store,
        catalogo=catalogo,
        selector=Selector(llm, catalogo),
        informacion=flujo,
        limits=build_limits(settings),
        hoy=lambda: datetime.now(ZoneInfo(settings.timezone)).date(),
        correo=settings.inscripciones_email,
        redactor=Redactor(llm) if settings.ia_redacta_respuestas else None,
    )
    return Aplicacion(
        agent=agent,
        store=store,
        modo_prueba=isinstance(registro, SimuladorRegistroConsultas),
        salud=salud,
        api=api,
        _recursos=(tarea_purga, llm, api, registro, store),
    )
