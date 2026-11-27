"""Entrada HTTP: autentica y persiste; el consumidor atiende el chat aparte."""

import hmac
import json
import argparse
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse

from asistente.config import Settings, get_settings
from asistente.infrastructure.storage.configuracion import ConfiguracionStore
from asistente.interfaces.admin import crear_router
from asistente.interfaces.configuracion import ConfiguracionViva
from asistente.infrastructure.meta.comentarios import normalizar_comentarios
from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.infrastructure.meta.seguridad import verificar_challenge, verificar_firma
from asistente.infrastructure.meta.store import ColaLlena, MetaEventStore
from asistente.meta_container import MetaRuntime, build_meta_runtime

log = logging.getLogger(__name__)



def _estado_ia(runtime) -> dict:
    """Resumen público del estado de Gemini: sin motivo ni detalles, solo si responde y desde cuándo falla."""
    salud = getattr(getattr(runtime, 'aplicacion', None), 'salud', None)
    if salud is None:
        return {'status': 'sin_datos'}
    e = salud.estado()
    if e.ok is None:
        return {'status': 'sin_datos'}
    if e.ok:
        return {'status': 'ok', 'ultimo_ok': e.ultimo_ok.isoformat()}
    return {'status': 'degradado', 'fallando_desde': e.desde.isoformat(), 'fallos_seguidos': e.fallos_seguidos}


def create_app(
    settings: Settings | None = None,
    runtime: MetaRuntime | None = None,
    config: ConfiguracionViva | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app):
        config = app.state.config
        try:
            if config is not None:
                await config.iniciar()
            else:
                app.state.runtime = runtime or build_meta_runtime(settings)
                if app.state.runtime:
                    await app.state.runtime.start()
            yield
        finally:
            if config is not None:
                await config.cerrar()
            elif app.state.runtime:
                await app.state.runtime.close()
            propio = getattr(app.state, 'admin_disparadores', None)
            if propio is not None:
                await propio.close()
            for nombre in ('admin_usuarios', 'admin_eventos', 'admin_comentarios', 'admin_moderacion', 'admin_vinculos'):
                propio = getattr(app.state, nombre, None)
                if propio is not None:
                    await propio.close()
            wp_admin = getattr(app.state, 'admin_wordpress_api', None)
            if wp_admin is not None:
                await wp_admin.close()
            chat_prueba = getattr(app.state, 'admin_chat', None)
            if chat_prueba is not None:
                await chat_prueba[1].close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.runtime = runtime
    app.state.settings = settings
    # Con base persistente, lo que se fija en el panel se aplica en caliente (ver configuracion.py).
    url = settings.database_url
    if config is not None:
        app.state.config = config
    elif runtime is None and url and ':memory:' not in url:
        app.state.config = ConfiguracionViva(app.state, settings, ConfiguracionStore(url))
    else:
        app.state.config = None
    app.include_router(crear_router(settings))

    @app.middleware('http')
    async def encabezados_admin(request, call_next):
        respuesta = await call_next(request)
        if request.url.path.startswith('/admin'):
            respuesta.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'"
            respuesta.headers['X-Content-Type-Options'] = 'nosniff'
            respuesta.headers['Referrer-Policy'] = 'no-referrer'
            if not request.url.path.startswith('/admin/static/'):
                respuesta.headers['Cache-Control'] = 'no-store'
        return respuesta

    @app.get('/')
    async def index():
        return RedirectResponse('/admin', status_code=302)

    def cuenta(canal):
        activo = app.state.runtime
        if activo is None or canal not in activo.cuentas:
            raise HTTPException(404, 'Canal no habilitado.')
        return activo.cuentas[canal]

    @app.get('/health')
    async def health():
        return {'status': 'ok'}

    @app.get('/ready')
    async def ready():
        activo = app.state.runtime
        if activo is None:
            raise HTTPException(503, 'Integración desactivada.')
        try:
            recuentos = await activo.store.recuentos()
        except Exception:
            raise HTTPException(503, 'Persistencia no disponible.') from None
        if not activo.consumidor.activo():
            raise HTTPException(503, 'Consumidor no disponible.')
        return {'status': 'ready', 'events': recuentos, 'requires_review': recuentos.get('review', 0) > 0,
                'ia': _estado_ia(activo)['status']}

    @app.get('/estado-ia')
    async def estado_ia():
        """Para un monitor externo: 200 si Gemini responde (o aún no hubo llamadas), 503 si falla.

        Es público y no revela el motivo ni datos de nadie; el detalle está en el panel y en el aviso.
        """
        activo = app.state.runtime
        if activo is None:
            raise HTTPException(503, 'Integración desactivada.')
        cuerpo = _estado_ia(activo)
        return JSONResponse(cuerpo, status_code=503 if cuerpo['status'] == 'degradado' else 200,
                            headers={'Cache-Control': 'no-store'})

    @app.post('/telegram/webhook')
    async def telegram_webhook(request: Request):
        """Pulsaciones de los botones y comandos de Telegram (moderación y publicaciones). Solo con el secreto que Telegram devuelve en cada llamada."""
        activo = app.state.runtime
        decisiones = getattr(activo, 'despachador', None) if activo is not None else None
        if decisiones is None or not decisiones.secreto:
            raise HTTPException(404)
        recibido = request.headers.get('x-telegram-bot-api-secret-token', '')
        if not hmac.compare_digest(recibido.encode(), decisiones.secreto.encode()):
            raise HTTPException(403, 'Secreto inválido.')
        cuerpo = await request.body()
        if len(cuerpo) > 65536:
            raise HTTPException(413)
        try:
            actualizacion = json.loads(cuerpo)
            if isinstance(actualizacion, dict):
                await decisiones.desde_telegram(actualizacion)
        except Exception as exc:
            # Siempre 200: si no, Telegram reintenta la misma pulsación una y otra vez.
            log.warning('Falló una pulsación de Telegram (%s)', type(exc).__name__)
        return {'ok': True}

    @app.get('/meta/{canal}/webhook', response_class=PlainTextResponse)
    async def challenge(canal: str, request: Request):
        configuracion = cuenta(canal)
        query = request.query_params
        respuesta = verificar_challenge(
            query.get('hub.mode', ''), query.get('hub.verify_token', ''),
            query.get('hub.challenge', ''), configuracion.verify_token,
        )
        if respuesta is None:
            raise HTTPException(403, 'Verificación inválida.')
        return respuesta

    @app.post('/meta/{canal}/webhook')
    async def webhook(canal: str, request: Request):
        configuracion = cuenta(canal)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > app.state.settings.meta_max_body_bytes:
                raise HTTPException(413, 'Evento demasiado grande.')
            body.extend(chunk)
        if not verificar_firma(bytes(body), request.headers.get('x-hub-signature-256'), configuracion.app_secret):
            raise HTTPException(403, 'Firma inválida.')
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError):
            raise HTTPException(400, 'JSON inválido.') from None
        if not isinstance(payload, dict):
            raise HTTPException(400, 'Evento inválido.')
        eventos = normalizar_eventos(payload, configuracion)
        activo = app.state.runtime  # puede haberse apagado mientras se leía el cuerpo
        if activo is None:
            raise HTTPException(503, 'Integración desactivada.')
        try:
            nuevos = await activo.store.guardar_eventos(eventos)
            if activo.comentarios is not None:
                nuevos += await activo.comentarios.guardar(normalizar_comentarios(payload, configuracion))
        except ColaLlena:
            raise HTTPException(503, 'Capacidad temporalmente agotada.') from None
        except Exception as exc:
            log.warning('No se pudo persistir webhook Meta (%s)', type(exc).__name__)
            raise HTTPException(503, 'No se pudo guardar el evento.') from None
        return {'accepted': nuevos}

    return app


def main():
    parser = argparse.ArgumentParser(description='Adaptador de mensajes privados Meta; una sola instancia.')
    parser.add_argument('operacion', nargs='?', default='servir', choices=['servir', 'estado', 'cerrar-revision'])
    parser.add_argument('evento', nargs='?')
    args = parser.parse_args()
    if args.operacion != 'servir':
        settings = get_settings()
        if not settings.database_url or ':memory:' in settings.database_url:
            parser.error('Se requiere DATABASE_URL persistente.')
        if args.operacion == 'cerrar-revision' and not args.evento:
            parser.error('Indicar la clave del evento revisado.')

        async def operar():
            store = MetaEventStore(settings.database_url)
            try:
                if args.operacion == 'estado':
                    print(json.dumps({'counts': await store.recuentos(), 'review': await store.revisiones()}))
                else:
                    print(json.dumps({'resolved': await store.cerrar_revision(args.evento)}))
            finally:
                await store.close()

        asyncio.run(operar())
        return
    import uvicorn

    # El access log podría incluir el verify_token de la URL de verificación.
    uvicorn.run('asistente.interfaces.meta.http:create_app', factory=True,
                host='127.0.0.1', port=8000, workers=1, access_log=False)
