"""Composición del adaptador Meta. El núcleo se ensambla en container.py."""

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import timedelta
from zoneinfo import ZoneInfo

from pydantic import SecretStr

from asistente.config import Settings
from asistente.container import build_application
from asistente.application.comentarios import AtenderComentario
from asistente.application.clasificacion_publicaciones import clasificar_publicacion
from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.comentarios import ComentarioStore, DisparadorStore
from asistente.infrastructure.meta.models import MetaCuenta
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.meta.comentarios import ConsumidorComentarios
from asistente.interfaces.meta.rechazos import VigiaRechazos
from asistente.interfaces.meta.worker import ConsumidorMeta
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository

log = logging.getLogger(__name__)


def cuentas_configuradas(settings: Settings) -> dict[str, MetaCuenta]:
    cuentas = {}
    for canal, habilitado, account_id, token, secret in (
        ('instagram', settings.meta_instagram_enabled, settings.meta_instagram_account_id,
         settings.meta_instagram_access_token, settings.meta_instagram_app_secret),
        ('messenger', settings.meta_messenger_enabled, settings.meta_messenger_page_id,
         settings.meta_messenger_access_token, settings.meta_messenger_app_secret),
    ):
        if not habilitado:
            continue
        if not re.fullmatch(r'v\d+\.\d+', settings.meta_graph_api_version):
            raise ValueError('Elegir META_GRAPH_API_VERSION para la app de Meta.')
        if not re.fullmatch(r'[0-9]+', account_id):
            raise ValueError(f'Configurar el ID de cuenta de {canal}.')
        if not secret.get_secret_value() or not settings.meta_verify_token.get_secret_value():
            raise ValueError(f'Configurar secretos de verificación de {canal}.')
        if settings.meta_send_enabled and not token.get_secret_value():
            raise ValueError(f'Configurar token de acceso de {canal} antes de habilitar envíos.')
        cuentas[canal] = MetaCuenta(
            channel=canal, account_id=account_id, access_token=token.get_secret_value(),
            app_secret=secret.get_secret_value(), verify_token=settings.meta_verify_token.get_secret_value(),
            api_version=settings.meta_graph_api_version,
        )
    return cuentas


@dataclass
class MetaRuntime:
    aplicacion: object
    store: MetaEventStore
    cuentas: dict
    clientes: dict
    consumidor: ConsumidorMeta
    comentarios: ComentarioStore | None = None
    consumidor_comentarios: ConsumidorComentarios | None = None
    disparadores: DisparadorStore | None = None
    recursos_extra: tuple = ()  # clientes de moderación (IA, Telegram y su almacén) que hay que cerrar
    decisiones: object | None = None  # DecisionesModeracion: ejecuta lo que se decide en Telegram o en el panel
    webhook_telegram: str = ""  # a dónde Telegram manda las pulsaciones de los botones
    webhook_telegram_ok: bool | None = None  # None = todavía no se intentó
    webhook_telegram_motivo: str = ""
    avisos_moderacion: object | None = None  # ModeracionStore compartido con el panel
    publicaciones: object | None = None  # Publicaciones: vínculo de publicaciones con programas y eventos
    despachador: object | None = None  # DespachadorTelegram: reparte lo que llega del webhook de Telegram
    silenciadas: object | None = None  # Silenciadas: freno de ráfagas y de bots, con su aviso por Telegram
    pausa: object | None = None  # Pausa: /pausa y /reanudar; ConfiguracionViva le conecta cómo guardar el cambio

    async def start(self):
        await self.store.inicializar()
        await self.store.recuperar_interrumpidos()
        await self.aplicacion.start()
        self.consumidor.iniciar()
        if self.comentarios is not None:
            await self.comentarios.inicializar()
            await self.comentarios.recuperar_interrumpidos()
            self.consumidor_comentarios.iniciar()
        if self.avisos_moderacion is not None:
            await self.avisos_moderacion.recuperar_interrumpidos()
        if self.publicaciones is not None:
            await self.publicaciones.iniciar()
        if self.despachador is not None and self.webhook_telegram:
            self.webhook_telegram_ok, self.webhook_telegram_motivo = await self.despachador.registrar_webhook(
                self.webhook_telegram)

    async def detener_consumidores(self, espera: float = 30):
        """Deja terminar a la vez el paso en curso de ambos consumidores (30 s cubren una llamada lenta a Gemini).

        Mientras tanto la bandeja sigue aceptando webhooks: lo que llegue lo toma el runtime siguiente."""
        consumidores = [c for c in (self.consumidor, self.consumidor_comentarios) if c is not None]
        resultados = await asyncio.gather(*(c.close(espera) for c in consumidores), return_exceptions=True)
        for r in resultados:
            if isinstance(r, Exception):
                log.warning('Error al detener un consumidor Meta (%s)', type(r).__name__)

    async def close(self):
        # Primero los consumidores: lo que procesen hasta terminar todavía usa publicaciones, Telegram y la base.
        await self.detener_consumidores()
        extras = (self.publicaciones, self.comentarios, self.disparadores, *self.recursos_extra,
                  getattr(self.silenciadas, 'store', None))
        for recurso in (*(r for r in extras if r), *self.clientes.values(), self.aplicacion, self.store):
            try:
                await recurso.close()
            except Exception as exc:
                log.warning('Error al cerrar adaptador Meta (%s)', type(exc).__name__)


def build_meta_runtime(settings: Settings) -> MetaRuntime | None:
    if settings.entorno == 'produccion' and (problemas := settings.problemas_produccion()):
        raise ValueError('Configuración no apta para producción: ' + ' '.join(problemas))
    if problemas := (*settings.problemas_moderacion(), *settings.problemas_publicaciones()):
        raise ValueError(" ".join(problemas))
    cuentas = cuentas_configuradas(settings)
    if not cuentas:
        return None
    if not settings.database_url or ':memory:' in settings.database_url:
        raise ValueError('Meta requiere DATABASE_URL persistente, no una base en memoria.')
    if not settings.gemini_api_key:
        raise ValueError('Configurar el proveedor del asistente antes de habilitar Meta.')
    # El modo de ensayo tampoco debe disparar el registro institucional real.
    efectivos = settings if settings.meta_send_enabled else settings.model_copy(
        update={'flacso_inquiries_token': SecretStr('')}
    )
    app = build_application(efectivos)
    store = MetaEventStore(
        settings.database_url, settings.meta_max_pending_events,
        retencion_revision=timedelta(days=settings.meta_review_retention_days)
        if settings.meta_review_retention_enabled else None,
    )
    clientes = {canal: MetaClient(cuenta) for canal, cuenta in cuentas.items()}
    disparadores = DisparadorStore(settings.database_url)
    catalogo_publicaciones = WordPressProgramasRepository(app.api)

    async def clasificar(publicacion_id: str) -> list[str]:
        # Solo se arma con comentarios activos. shortcut: los ids de Facebook son «página_publicación» y los de
        # Instagram solo dígitos; si una red cambia de formato, guardar el canal en el comentario y pasarlo.
        cliente = clientes.get('messenger' if '_' in publicacion_id else 'instagram')
        publicacion = await cliente.obtener_publicacion(publicacion_id) if cliente is not None else None
        if publicacion is None or not publicacion.titulo:
            return []
        programas = await catalogo_publicaciones.listar()
        return [p.nombre for p in clasificar_publicacion(publicacion.titulo, programas)]

    resolutor_anuncios = None
    if settings.meta_ads_access_token.get_secret_value() and 'messenger' in cuentas:
        from asistente.infrastructure.meta.anuncios import ResolutorAnuncios

        resolutor_anuncios = ResolutorAnuncios(
            settings.meta_ads_access_token.get_secret_value(), cuentas['messenger'].api_version,
            cuentas['messenger'].app_secret, cuenta_publicitaria=settings.meta_ads_account_id,
        )
    publicaciones = None
    if settings.meta_publicaciones_enabled and 'instagram' in cuentas:
        from asistente.infrastructure.meta.publicaciones import PublicacionStore
        from asistente.infrastructure.telegram.client import TelegramClient
        from asistente.infrastructure.wordpress.eventos import WordPressEventosRepository
        from asistente.interfaces.meta.publicaciones import Publicaciones

        zona = ZoneInfo(settings.timezone)
        telegram_publicaciones = TelegramClient(settings.telegram_bot_token.get_secret_value(), settings.telegram_chat_id)
        publicaciones = Publicaciones(
            PublicacionStore(settings.database_url), telegram_publicaciones, clientes['instagram'],
            catalogo_publicaciones, WordPressEventosRepository(app.api, zona), zona=zona,
            facebook=clientes.get('messenger'),
            anuncios=resolutor_anuncios if resolutor_anuncios and resolutor_anuncios.cuenta_publicitaria else None,
        )
    vigia = VigiaRechazos()  # compartido: un solo aviso por red, sea por comentarios o por mensajes
    cuentas_runtime = frozenset((canal, c.account_id) for canal, c in cuentas.items())
    from asistente.infrastructure.meta.silenciadas import SilenciadasStore
    from asistente.interfaces.meta.pausa import Pausa
    from asistente.interfaces.meta.silenciadas import Silenciadas

    silenciadas = Silenciadas(
        SilenciadasStore(settings.database_url), base_url=settings.public_base_url, zona=ZoneInfo(settings.timezone),
        mensajes=settings.freno_mensajes, minutos=settings.freno_minutos,
        reanudar_minutos=settings.freno_reanudar_minutos, deteccion=settings.deteccion_bots_enabled, enlace_panel=True,
    )
    consumidor = ConsumidorMeta(app.agent, store, clientes, enviar=settings.meta_send_enabled,
                               silenciadas=silenciadas, pausada=settings.respuestas_pausadas,
                               procesamiento_timeout=settings.meta_processing_timeout_seconds,
                               disparadores=disparadores, programas=catalogo_publicaciones, sesiones=app.store,
                               publicaciones=publicaciones, cuentas=cuentas_runtime, anuncios=resolutor_anuncios, vigia=vigia)
    runtime = MetaRuntime(app, store, cuentas, clientes, consumidor,
                          disparadores=disparadores, publicaciones=publicaciones, silenciadas=silenciadas)
    if publicaciones is not None:
        runtime.recursos_extra = (telegram_publicaciones,)
    if resolutor_anuncios is not None:
        runtime.recursos_extra = (*runtime.recursos_extra, resolutor_anuncios)
    # Avisos de salud de la IA (cae / se recupera). Sin Telegram configurado solo quedan en el log y en /estado-ia.
    avisos = None
    salud = getattr(app, 'salud', None)
    if salud is not None and settings.telegram_bot_token.get_secret_value() and settings.telegram_chat_id.strip():
        from asistente.infrastructure.telegram.client import TelegramClient

        avisos = TelegramClient(settings.telegram_bot_token.get_secret_value(), settings.telegram_chat_id)

        async def avisar(texto: str) -> None:
            enviado, motivo = await avisos.enviar(texto)
            if not enviado:
                log.warning('No se pudo avisar por Telegram el estado de la IA (%s)', motivo)

        salud.avisar = avisar
        runtime.recursos_extra = (*runtime.recursos_extra, avisos)
    telegram_moderacion = None
    async def etiquetas(publicacion_id: str):
        """Lo vinculado a la publicación; de paso, si nadie la conocía, se pregunta por ella en Telegram."""
        await publicaciones.registrar_interaccion(publicacion_id)
        return await publicaciones.vinculos(publicacion_id)

    if publicaciones is None:
        etiquetas = None
    if settings.meta_comentarios_enabled and ('instagram' in cuentas or 'messenger' in cuentas):
        runtime.comentarios = ComentarioStore(settings.database_url, settings.meta_max_pending_events)
        moderacion = None
        if settings.meta_moderacion_enabled:
            from asistente.application.moderacion import ClasificadorMixto, ClasificadorModeracion
            from asistente.container import build_llm
            from asistente.infrastructure.meta.moderacion import ModeracionStore
            from asistente.infrastructure.telegram.client import TelegramClient
            from asistente.interfaces.meta.moderacion import DecisionesModeracion, Moderacion

            llm = build_llm(settings)  # la clave ya se exigió arriba
            extra = tuple(p.strip() for p in settings.moderacion_palabras_extra.split(",") if p.strip())
            permitidas = tuple(p.strip() for p in settings.moderacion_palabras_permitidas.split(",") if p.strip())
            telegram = avisos or TelegramClient(settings.telegram_bot_token.get_secret_value(), settings.telegram_chat_id)
            almacen = ModeracionStore(settings.database_url)
            runtime.decisiones = DecisionesModeracion(
                almacen, runtime.comentarios, clientes.get("instagram"), telegram, settings.operadores_telegram,
                permite_eliminar=settings.meta_send_enabled, facebook=clientes.get("messenger"),
            )
            runtime.avisos_moderacion = almacen
            telegram_moderacion = telegram
            runtime.recursos_extra = tuple(dict.fromkeys(r for r in (*runtime.recursos_extra, llm, telegram, almacen) if r is not None))
            clasificador = ClasificadorMixto(ClasificadorModeracion(llm), extra, permitidas)
            moderacion = Moderacion(clasificador, telegram, almacen, permite_eliminar=settings.meta_send_enabled)
        runtime.consumidor_comentarios = ConsumidorComentarios(
            AtenderComentario(app.agent, disparadores, clasificar, etiquetas,
                              foco=lambda programa: consumidor._foco(programa, 'cualquiera')),
            runtime.comentarios, clientes,
            sesiones=app.store,
            enviar=settings.meta_send_enabled, ventana_horas=settings.meta_comentarios_ventana_horas,
            procesamiento_timeout=settings.meta_processing_timeout_seconds, moderacion=moderacion,
            cuentas=cuentas_runtime, vigia=vigia, pausada=settings.respuestas_pausadas,
        )
    # El webhook de Telegram sirve a la moderación y a las publicaciones: existe si alguna de las dos está activa.
    telegram = telegram_publicaciones if publicaciones is not None else telegram_moderacion
    if (canal_avisos := avisos or telegram) is not None:
        vigia.avisar = canal_avisos.enviar
        silenciadas.telegram = canal_avisos
        silenciadas.botones = telegram is not None  # sin webhook nadie atiende «Reanudar»
    if telegram is not None:
        from asistente.interfaces.meta.estado import resumen_estado
        from asistente.interfaces.meta.telegram import DespachadorTelegram

        async def estado() -> str:
            return await resumen_estado(runtime, enviar=settings.meta_send_enabled, zona=ZoneInfo(settings.timezone))

        runtime.pausa = Pausa(telegram, lambda: consumidor.pausada)
        runtime.despachador = DespachadorTelegram(
            telegram, settings.operadores_telegram, runtime.decisiones, publicaciones, estado,
            silenciadas=silenciadas, pausa=runtime.pausa)
        runtime.webhook_telegram = f"{settings.public_base_url.rstrip('/')}/telegram/webhook"
    return runtime
