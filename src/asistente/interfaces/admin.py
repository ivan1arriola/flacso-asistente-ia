"""Rutas del panel local de administración."""

import asyncio
import hashlib
import hmac
import logging
import re
import secrets
import time
from functools import cache
from importlib import resources
from datetime import UTC, datetime
from base64 import urlsafe_b64decode, urlsafe_b64encode
from html import escape
from urllib.parse import parse_qs, urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from pydantic import SecretStr

from asistente.config import EDITABLES, Settings, a_guardable, a_pantalla, valor_visible
from asistente.infrastructure.meta.admin_usuarios import MIN_CLAVE, AdminUsuarioStore, hash_clave, verificar_clave
from asistente.infrastructure.meta.comentarios import ComentarioStore
from asistente.infrastructure.meta.silenciadas import SilenciadasStore
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces import admin_vistas
from asistente.interfaces.admin_vistas import CampoConfig, EstadoPanel, SesionVista, vista_configuracion
from asistente.interfaces.meta.silenciadas import Silenciadas

log = logging.getLogger(__name__)
COOKIE = "admin_sesion"
DURACION = 8 * 3600
RUTA = "/admin"
_RETENCION_FALLOS = 15 * 60
_MAX_FALLOS = 4096
_fallos: dict[tuple[str, ...], tuple[int, float, float]] = {}
_intentos_en_curso: set[tuple[str, ...]] = set()
_verificaciones = asyncio.Semaphore(4)


async def _verificar_clave_limitada(clave: str, almacenado: str) -> bool:
    await _verificaciones.acquire()
    try:
        calculo = asyncio.get_running_loop().run_in_executor(None, verificar_clave, clave, almacenado)
    except Exception:
        _verificaciones.release()
        raise
    # Un pedido HTTP cancelado no detiene el hilo que calcula scrypt.
    calculo.add_done_callback(lambda _: _verificaciones.release())
    try:
        return await asyncio.shield(calculo)
    except asyncio.CancelledError:
        await asyncio.shield(calculo)
        raise


@cache
def _estatico(nombre: str) -> str:
    """CSS y JS del panel, leídos una sola vez del paquete."""
    return resources.files("asistente.interfaces").joinpath("static", nombre).read_text(encoding="utf-8")


async def _leer_form(request: Request) -> dict[str, str]:
    cuerpo = await request.body()
    if len(cuerpo) > 64 * 1024:
        raise HTTPException(413)
    return {k: v[0] for k, v in parse_qs(cuerpo.decode("utf-8", "replace"), keep_blank_values=True).items()}


def _codificar(valor: str) -> str:
    return urlsafe_b64encode(valor.encode()).decode().rstrip("=")


def _decodificar(valor: str) -> str:
    return urlsafe_b64decode(valor + "=" * (-len(valor) % 4)).decode()


def _hash(token: str, payload: str) -> str:
    return hmac.new(token.encode(), payload.encode(), hashlib.sha256).hexdigest()


def _pagina(titulo: str, contenido: str) -> HTMLResponse:
    # Página mínima para mensajes de bloqueo, sin pasar por las vistas.
    return HTMLResponse(f"<!doctype html><html lang='es'><meta charset='utf-8'><title>{escape(titulo)}</title><body><h1>{escape(titulo)}</h1>{contenido}</body></html>", headers={"Cache-Control": "no-store"})


def _defecto(variable: str) -> str:
    """El valor por defecto del ajuste, como se muestra en el panel."""
    valor = Settings.model_fields[variable].default
    return a_pantalla(variable, str(valor).lower() if isinstance(valor, bool) else str(valor))


def _igual(variable: str, escrito: str, guardado: str) -> bool:
    """Lo escrito en el panel (en su unidad) contra lo guardado (en segundos): sin cambios falsos por «60» y «60.0»."""
    if EDITABLES[variable].tipo != "numero":
        return escrito == guardado
    return a_guardable(variable, escrito) == a_guardable(variable, a_pantalla(variable, guardado))


def crear_router(settings: Settings) -> APIRouter:
    token = settings.admin_token.get_secret_value()
    firma = settings.admin_session_secret.get_secret_value()
    if firma and (len(firma.strip()) < 32 or hmac.compare_digest(firma.encode(), token.encode())):
        raise ValueError("ADMIN_SESSION_SECRET debe tener al menos 32 caracteres y ser distinta de ADMIN_TOKEN.")
    firma = firma or secrets.token_urlsafe(32)
    bloqueo_arranque = asyncio.Lock()

    def persistente(request: Request):
        if not settings.database_url or (":memory:" in settings.database_url and not settings.database_url.startswith("sqlite")):
            raise HTTPException(404)
        estado = request.app.state
        if getattr(estado, "admin_usuarios", None) is None:
            estado.admin_usuarios = AdminUsuarioStore(settings.database_url)
        return estado.admin_usuarios

    async def exigir_panel_activo(request: Request):
        usuarios = persistente(request)
        if not await usuarios.hay_activos():
            raise HTTPException(404)

    router = APIRouter(dependencies=[Depends(exigir_panel_activo)] if not token else [])

    def bandejas(request: Request):
        runtime = getattr(request.app.state, "runtime", None)
        if runtime is not None:
            return runtime.store, runtime.comentarios
        estado = request.app.state
        if getattr(estado, "admin_eventos", None) is None:
            estado.admin_eventos = MetaEventStore(settings.database_url)
        if getattr(estado, "admin_comentarios", None) is None:
            estado.admin_comentarios = ComentarioStore(settings.database_url)
        return estado.admin_eventos, estado.admin_comentarios

    def sesion(request: Request):
        raw = request.cookies.get(COOKIE, "").split(".")
        if len(raw) != 3 or raw[2] != "v2":
            return None
        try:
            contenido = _decodificar(raw[0])
            vencimiento, usuario, csrf, cambio, huella = contenido.split("|", 4)
            if int(vencimiento) < time.time() or not hmac.compare_digest(raw[1], _hash(firma, raw[0])):
                return None
            return {"usuario": usuario, "csrf": csrf, "cambio": cambio == "1", "huella": huella}
        except (ValueError, UnicodeError):
            return None

    def huella_cuenta(hash_clave: str, csrf: str) -> str:
        # El hash scrypt cambia de sal en cada reinicio de clave y queda en el servidor.
        return _hash(firma, f"cuenta:{csrf}:{hash_clave}")

    async def exigir(request: Request, rol: str | None = None):
        actual = sesion(request)
        if actual is None:
            raise HTTPException(303, headers={"Location": RUTA + "/entrar"})
        users = persistente(request)
        cuenta = await users.obtener(actual["usuario"])
        if (cuenta is None or not cuenta["activo"]
                or not hmac.compare_digest(actual["huella"], huella_cuenta(cuenta["hash_clave"], actual["csrf"]))):
            raise HTTPException(303, headers={"Location": RUTA + "/entrar"})
        actual["rol"] = cuenta["rol"]
        actual["hash_clave"] = cuenta["hash_clave"]
        if actual["cambio"] and request.url.path != RUTA + "/clave":
            raise HTTPException(303, headers={"Location": RUTA + "/clave"})
        if rol == "admin" and actual["rol"] != "admin":
            raise HTTPException(403)
        return actual

    def servicio_silenciadas(request: Request) -> Silenciadas:
        """El de la integración en marcha; si no hay, uno propio solo con el almacén (sin Telegram)."""
        estado = request.app.state
        propio = getattr(getattr(estado, "runtime", None), "silenciadas", None)
        if propio is not None:
            return propio
        if getattr(estado, "admin_silenciadas", None) is None:
            estado.admin_silenciadas = Silenciadas(SilenciadasStore(settings.database_url))
        return estado.admin_silenciadas

    async def estado_panel(request: Request) -> EstadoPanel:
        actual, config = vigente(request), getattr(request.app.state, "config", None)
        desde = ""
        if actual.respuestas_pausadas and config is not None:
            # El último cambio de la pausa en el historial; más viejo que los últimos 50 cambios: se omite la hora.
            try:
                zona = ZoneInfo(actual.timezone)
                for h in await config.store.historial(50):
                    if h["variable"] == "respuestas_pausadas":
                        fecha = (h["fecha"] if h["fecha"].tzinfo else h["fecha"].replace(tzinfo=UTC)).astimezone(zona)
                        hora = fecha.strftime("%H:%M")
                        desde = f"las {hora}" if fecha.date() == datetime.now(zona).date() else f"el {fecha:%d/%m} a las {hora}"
                        break
            except Exception as exc:  # el aviso de estado nunca debe tumbar una pantalla
                log.warning("No se pudo leer desde cuándo está la pausa (%s)", type(exc).__name__)
        try:
            silenciadas = await servicio_silenciadas(request).store.contar()
        except Exception as exc:
            log.warning("No se pudo contar las conversaciones silenciadas (%s)", type(exc).__name__)
            silenciadas = None
        return EstadoPanel(actual.respuestas_pausadas, desde, actual.meta_send_enabled, silenciadas)

    async def sesion_actual(request: Request) -> SesionVista:
        s = await exigir(request)
        return SesionVista(s["usuario"], s["rol"], s["csrf"], await estado_panel(request))

    async def sesion_admin(request: Request) -> SesionVista:
        s = await exigir(request, "admin")
        return SesionVista(s["usuario"], s["rol"], s["csrf"], await estado_panel(request))

    async def formulario(request: Request, rol: str | None = None):
        actual = await exigir(request, rol)
        datos = await _leer_form(request)
        if not hmac.compare_digest(datos.get("csrf", ""), actual["csrf"]):
            raise HTTPException(403, "Formulario vencido o inválido.")
        return actual, datos

    def seguro(request: Request) -> bool:
        return settings.entorno == "produccion" or request.url.scheme == "https"

    def cookie(request: Request, usuario: str, hash_clave: str, cambio=False):
        vence = str(int(time.time()) + DURACION)
        csrf = secrets.token_urlsafe(24)
        payload = _codificar("|".join((vence, usuario, csrf, "1" if cambio else "0", huella_cuenta(hash_clave, csrf))))
        r = RedirectResponse(RUTA + ("/clave" if cambio else "/chat"), status_code=303)
        r.set_cookie(COOKIE, f"{payload}.{_hash(firma, payload)}.v2", max_age=DURACION, httponly=True, secure=seguro(request), samesite="strict", path="/admin")
        return r

    @router.get("/admin/static/admin.css")
    async def css():
        return Response(_estatico("admin.css"), media_type="text/css", headers={"Cache-Control": "public, max-age=60"})

    @router.get("/admin/static/admin.js")
    async def js():
        return Response(_estatico("admin.js"), media_type="application/javascript", headers={"Cache-Control": "public, max-age=60"})

    @router.get("/admin")
    async def raiz():
        return RedirectResponse(RUTA + "/chat", status_code=302)

    @router.get("/admin/entrar", response_class=HTMLResponse)
    async def entrar(request: Request):
        persistente(request)
        return HTMLResponse(admin_vistas.vista_login())

    @router.post("/admin/entrar")
    async def entrar_post(request: Request):
        usuarios = persistente(request)
        datos = await _leer_form(request)
        nombre, clave = datos.get("usuario", "").strip(), datos.get("clave", "")
        ip = request.client.host if request.client else "desconocida"
        llaves = ((ip, nombre.casefold()), (ip,))
        ahora = time.monotonic()
        for llave in [k for k, (_, _, ultimo_fallo) in _fallos.items() if ahora - ultimo_fallo >= _RETENCION_FALLOS]:
            del _fallos[llave]
        for llave in llaves:
            _, hasta, _ = _fallos.get(llave, (0, 0, 0))
            if llave in _intentos_en_curso or ahora < hasta:
                return _pagina("Entrar", "<p>Demasiados intentos. Esperá un momento.</p>")
        _intentos_en_curso.update(llaves)
        try:
            cuenta = await usuarios.obtener(nombre)
            valido = bool(cuenta and cuenta["activo"] and await _verificar_clave_limitada(clave, cuenta["hash_clave"]))
            bootstrap = bool(valido and nombre == "admin" and token and hmac.compare_digest(clave.encode(), token.encode()))
            if not cuenta and nombre == "admin" and token and hmac.compare_digest(clave.encode(), token.encode()):
                async with bloqueo_arranque:
                    if await usuarios.cantidad() == 0 and await usuarios.crear("admin", token, "admin"):
                        cuenta = await usuarios.obtener("admin")
                        valido, bootstrap = True, True
            if not valido:
                logging.getLogger("asistente.admin").warning("login fallido")
                ahora = time.monotonic()
                for llave in llaves:
                    n, _, _ = _fallos.pop(llave, (0, 0, 0))
                    n += 1
                    espera = min(300, 2 ** min(n, 8))
                    _fallos[llave] = (n, ahora + espera, ahora)
                    if len(_fallos) > _MAX_FALLOS:
                        del _fallos[next(iter(_fallos))]
                await asyncio.sleep(0.15)
                return HTMLResponse(admin_vistas.vista_login("Usuario o clave incorrectos."))
            for llave in llaves:
                _fallos.pop(llave, None)
            if not bootstrap:
                await usuarios.registrar_ingreso(nombre)
            return cookie(request, nombre, cuenta["hash_clave"], bootstrap)
        finally:
            _intentos_en_curso.difference_update(llaves)

    @router.post("/admin/salir")
    async def salir(request: Request):
        await formulario(request)
        r = RedirectResponse("/admin/entrar", status_code=303)
        r.delete_cookie(COOKIE, path="/admin", secure=seguro(request), httponly=True, samesite="strict")
        return r

    @router.get("/admin/clave")
    async def clave_get(s: SesionVista = Depends(sesion_actual)):
        return HTMLResponse(admin_vistas.vista_cambiar_clave(s))

    @router.post("/admin/clave")
    async def clave_post(request: Request):
        s, d = await formulario(request); usuarios = persistente(request)
        hash_previo = s["hash_clave"]
        if not await _verificar_clave_limitada(d.get('actual',''), hash_previo) or len(d.get('nueva','')) < MIN_CLAVE or d.get('nueva') != d.get('repetir') or (token and hmac.compare_digest(d.get('nueva','').encode(), token.encode())):
            html = admin_vistas.vista_cambiar_clave(SesionVista(s["usuario"], s["rol"], s["csrf"]), f"La clave debe tener al menos {MIN_CLAVE} caracteres y coincidir.")
            return HTMLResponse(html, status_code=400)
        hash_nuevo = await usuarios.cambiar_clave(s["usuario"], d["nueva"], hash_previo=hash_previo)
        if hash_nuevo is None:
            return RedirectResponse(RUTA + "/entrar", status_code=303)
        return cookie(request, s["usuario"], hash_nuevo)

    def estado_ia(request: Request):
        """Estado de Gemini del servicio en ejecución, o None si no hay integración activa."""
        activo = getattr(request.app.state, "runtime", None)
        salud = getattr(getattr(activo, "aplicacion", None), "salud", None)
        return salud.estado() if salud is not None else None

    def vigente(request: Request) -> Settings:
        config = getattr(request.app.state, "config", None)
        if config is not None:
            return config.efectivos
        return getattr(request.app.state, "settings", settings)

    @router.get("/admin/configuracion")
    async def configuracion(request: Request, aviso: str = "", error: str = "", s: SesionVista = Depends(sesion_actual)):
        actual, config = vigente(request), getattr(request.app.state, "config", None)
        campos = [
            CampoConfig(k, e.grupo, e.tipo, a_pantalla(k, valor_visible(actual, k)),
                        config.origen(k) if config else ".env", e.opciones, e.unidad,
                        _defecto(k) if e.tipo != "secreto" else "")
            for k, e in EDITABLES.items()
        ]
        enmascaradas = {"admin_token", "admin_session_secret", "database_url"}
        fijas = [
            (k, "configurada" if k in enmascaradas and v else str(v) if k not in enmascaradas else "vacía",
             "secreto" if k in enmascaradas else "")
            for k, v in actual.model_dump().items() if k not in EDITABLES
        ]
        historial = await config.store.historial() if config else []
        editable = config is not None and s.rol == "admin"
        return HTMLResponse(vista_configuracion(s, campos, fijas, historial, editable, aviso, error, ia=estado_ia(request)))

    @router.post("/admin/configuracion")
    async def configuracion_post(request: Request):
        s, d = await formulario(request, "admin")
        config = getattr(request.app.state, "config", None)
        if config is None:
            raise HTTPException(404)
        actual = vigente(request)
        restaurar = [k for k in EDITABLES if d.get(f"restaurar__{k}") == "si"]
        valores: dict[str, str] = {}
        for k, e in EDITABLES.items():
            if k in restaurar:
                continue
            if e.tipo == "secreto":
                if d.get(f"borrar__{k}") == "si":
                    valores[k] = ""
                elif d.get(f"v__{k}", "").strip():
                    valores[k] = d[f"v__{k}"].strip()
            elif f"v__{k}" in d and not _igual(k, d[f"v__{k}"].strip(), valor_visible(actual, k)):
                valores[k] = a_guardable(k, d[f"v__{k}"].strip())
        reanuda = actual.respuestas_pausadas and (
            valores.get("respuestas_pausadas") == "false"
            or ("respuestas_pausadas" in restaurar and not config.base.respuestas_pausadas))
        if reanuda and d.get("confirmar") != "si" and d.get("confirmacion", "") != "CONFIRMAR":
            return RedirectResponse(RUTA + "/configuracion?" + urlencode(
                {"error": "Para reanudar las respuestas tildá «Confirmo que se vuelve a contestar»."}), status_code=303)
        motivo = await config.aplicar(valores, restaurar, s["usuario"], d.get("confirmacion", ""))
        destino = RUTA + "/configuracion?" + urlencode({"error": motivo} if motivo else {"aviso": "Configuración aplicada."})
        return RedirectResponse(destino, status_code=303)

    @router.post("/admin/pausa")
    async def pausa(request: Request):
        s, d = await formulario(request, "admin")
        config = getattr(request.app.state, "config", None)
        volver = d.get("volver", "")
        volver = volver if volver in admin_vistas._VOLVER.values() else RUTA + "/chat"
        accion = d.get("accion", "")
        error = ""
        if accion not in ("pausar", "reanudar"):
            error = "Acción inválida."
        elif accion == "reanudar" and d.get("confirmar") != "si":
            error = "Para reanudar hay que confirmar."
        elif config is None:
            error = "No se puede pausar: la configuración del panel no está disponible."
        elif (accion == "pausar") != vigente(request).respuestas_pausadas:
            error = await config.fijar_pausa(accion == "pausar", s["usuario"]) or ""
        if error:
            # Solo estas pantallas muestran ?error=; desde las demás se vuelve a Configuración.
            pantalla = volver if volver in (RUTA + "/moderacion", RUTA + "/silenciadas", RUTA + "/configuracion") else RUTA + "/configuracion"
            return RedirectResponse(pantalla + "?" + urlencode({"error": error}), status_code=303)
        return RedirectResponse(volver, status_code=303)

    @router.get("/admin/silenciadas")
    async def silenciadas_get(request: Request, motivo: str = "", aviso: str = "", error: str = "",
                              s: SesionVista = Depends(sesion_actual)):
        servicio, actual = servicio_silenciadas(request), vigente(request)
        motivo = motivo if motivo in ("rafaga", "bot", "manual") else ""
        return HTMLResponse(admin_vistas.vista_silenciadas(
            s, await servicio.store.listar(motivo or None), motivo, actual.freno_reanudar_minutos,
            ZoneInfo(actual.timezone), aviso, error))

    @router.post("/admin/silenciadas/accion")
    async def silenciadas_accion(request: Request):
        s, d = await formulario(request, "admin")
        motivo = d.get("motivo", "")
        destino = RUTA + "/silenciadas?" + (urlencode({"motivo": motivo}) + "&" if motivo else "")
        if d.get("accion") not in ("r", "p") or not d.get("id", "").isdecimal() or not d.get("episodio", "").isdecimal():
            return RedirectResponse(destino + urlencode({"error": "Acción inválida."}), status_code=303)
        servicio = servicio_silenciadas(request)
        hecho, texto = await servicio.decidir(
            d["accion"], int(d["id"]), int(d["episodio"]), f"panel:{s['usuario']}",
            (await servicio.store.obtener(int(d["id"])) or {}).get("mensaje_id"),
            viejo="Esa conversación ya cambió: actualizá la lista.")
        return RedirectResponse(destino + urlencode({"aviso" if hecho else "error": texto}), status_code=303)

    chat_lock = asyncio.Lock()

    async def aplicacion_de_prueba(request: Request):
        """El asistente real en modo prueba: memoria aparte, sin registrar consultas ni mandar correos.

        Se reconstruye cuando cambia la configuración (por ejemplo la clave de Gemini).
        """
        from asistente.container import build_application

        actual = vigente(request)
        if not actual.gemini_api_key.get_secret_value():
            return None, "Falta la clave de Gemini. Cargala en Configuración y volvé acá."
        prueba = actual.model_copy(update={
            "database_url": "", "flacso_inquiries_token": SecretStr(""), "retention_purge_enabled": False,
        })
        huella = (prueba.gemini_api_key.get_secret_value(), prueba.model_dump_json())
        async with chat_lock:
            guardada = getattr(request.app.state, "admin_chat", None)
            if guardada is not None and guardada[0] == huella:
                return guardada[1], ""
            if guardada is not None:
                await guardada[1].close()
                request.app.state.admin_chat = None
            try:
                app_prueba = build_application(prueba)
            except Exception as exc:
                log.warning("No se pudo armar el chat de prueba (%s)", type(exc).__name__)
                return None, "No se pudo armar el asistente con la configuración actual."
            request.app.state.admin_chat = (huella, app_prueba)
            return app_prueba, ""

    def cliente_meta(request: Request, canal: str = "instagram"):
        """(cliente de Instagram o de la Página de Facebook, motivo): armado con lo ya aplicado. Quien lo pide lo cierra."""
        from asistente.infrastructure.meta.client import MetaClient
        from asistente.infrastructure.meta.models import MetaCuenta

        actual = vigente(request)
        if canal == "messenger":
            red, cuenta_id = "Facebook", actual.meta_messenger_page_id
            acceso, secreto = actual.meta_messenger_access_token.get_secret_value(), actual.meta_messenger_app_secret.get_secret_value()
        else:
            red, cuenta_id = "Instagram", actual.meta_instagram_account_id
            acceso, secreto = actual.meta_instagram_access_token.get_secret_value(), actual.meta_instagram_app_secret.get_secret_value()
        if not (cuenta_id and acceso and actual.meta_graph_api_version):
            return None, f"Faltan el ID de la cuenta, el token de acceso o la versión de Graph de {red}."
        return MetaClient(MetaCuenta(canal, cuenta_id, acceso, secreto, "", actual.meta_graph_api_version)), ""

    def almacenes_moderacion(request: Request):
        """(almacén de avisos, almacén de comentarios): los de la integración si existe; si no, propios."""
        from asistente.infrastructure.meta.comentarios import ComentarioStore
        from asistente.infrastructure.meta.moderacion import ModeracionStore

        estado = request.app.state
        runtime = getattr(estado, "runtime", None)
        if getattr(runtime, "avisos_moderacion", None) is not None:
            avisos = runtime.avisos_moderacion
        else:
            if getattr(estado, "admin_moderacion", None) is None:
                estado.admin_moderacion = ModeracionStore(settings.database_url)
            avisos = estado.admin_moderacion
        _, comentarios = bandejas(request)
        if comentarios is None:
            if getattr(estado, "admin_comentarios", None) is None:
                estado.admin_comentarios = ComentarioStore(settings.database_url)
            comentarios = estado.admin_comentarios
        return avisos, comentarios

    @router.get("/admin/moderacion")
    async def moderacion(request: Request, aviso: str = "", error: str = "", s: SesionVista = Depends(sesion_actual)):
        avisos, comentarios = almacenes_moderacion(request)
        actual = vigente(request)
        runtime = getattr(request.app.state, "runtime", None)
        diagnostico = admin_vistas.diagnostico_moderacion(
            actual, getattr(runtime, "webhook_telegram_ok", None), getattr(runtime, "webhook_telegram_motivo", ""),
            await comentarios.ultimo_recibido(), datetime.now(UTC))
        vista = admin_vistas.vista_moderacion(s, await avisos.listar(),
                       actual.meta_moderacion_enabled, aviso, error,
                       puede_eliminar=actual.meta_send_enabled, estadisticas=await avisos.estadisticas(), diagnostico=diagnostico)
        return HTMLResponse(vista)

    @router.post("/admin/moderacion/accion")
    async def moderacion_accion(request: Request):
        s, d = await formulario(request)
        from asistente.infrastructure.telegram.client import TelegramClient
        from asistente.interfaces.meta.moderacion import DecisionesModeracion

        destino = RUTA + "/moderacion?"
        accion, comentario_id = d.get("accion", ""), d.get("comentario_id", "")
        if accion not in ("ocultar", "eliminar", "falsa_alarma", "mostrar", "reintentar_aviso") or not comentario_id:
            return RedirectResponse(destino + urlencode({"error": "Acción inválida."}), status_code=303)
        if accion == "eliminar" and d.get("confirmar") != "si":
            return RedirectResponse(destino + urlencode({"error": "Para eliminar hay que confirmar."}), status_code=303)
        avisos, comentarios = almacenes_moderacion(request)
        canal = await comentarios.canal(comentario_id) or "instagram"
        cliente, motivo = cliente_meta(request, canal)
        if cliente is None and accion != "reintentar_aviso":
            return RedirectResponse(destino + urlencode({"error": motivo}), status_code=303)
        actual = vigente(request)
        telegram = None
        if actual.telegram_bot_token.get_secret_value() and actual.telegram_chat_id.strip():
            telegram = TelegramClient(actual.telegram_bot_token.get_secret_value(), actual.telegram_chat_id)
        try:
            resultado = await DecisionesModeracion(
                avisos, comentarios, cliente if canal == "instagram" else None, telegram,
                permite_eliminar=actual.meta_send_enabled,
                facebook=cliente if canal == "messenger" else None).aplicar(
                comentario_id, accion, f"panel:{s['usuario']}")
        finally:
            if cliente is not None:
                await cliente.close()
            if telegram is not None:
                await telegram.close()
        log.info("Moderación (%s) por %s: %s", accion, s["usuario"], "ok" if resultado.ok else "sin cambios")
        return RedirectResponse(
            destino + urlencode({"aviso": resultado.mensaje} if resultado.ok else {"error": resultado.mensaje}),
            status_code=303)

    @router.post("/admin/configuracion/telegram-prueba")
    async def telegram_prueba(request: Request):
        s, _ = await formulario(request, "admin")
        from asistente.infrastructure.telegram.client import TelegramClient

        actual = vigente(request)
        destino = RUTA + "/configuracion?"
        token_bot, chat = actual.telegram_bot_token.get_secret_value(), actual.telegram_chat_id
        if not (token_bot and chat.strip()):
            return RedirectResponse(destino + urlencode({"error": "Primero aplicá el token del bot y el chat de Telegram."}),
                                    status_code=303)
        cliente = TelegramClient(token_bot, chat)
        try:
            enviado, motivo = await cliente.enviar(
                f"✅ Prueba desde el panel del Asistente IA de FLACSO Uruguay (usuario {s['usuario']}). "
                "Acá van a llegar los avisos de comentarios ocultos."
            )
        finally:
            await cliente.close()
        if enviado:
            return RedirectResponse(destino + urlencode({"aviso": "Mensaje de prueba enviado por Telegram."}), status_code=303)
        pista = " Revisá que el bot esté en el chat y que el ID sea correcto." if motivo.startswith("http_4") else ""
        return RedirectResponse(destino + urlencode({"error": f"Telegram no aceptó el mensaje ({motivo}).{pista}"}),
                                status_code=303)

    @router.post("/admin/configuracion/telegram-botones-prueba")
    async def telegram_botones_prueba(request: Request):
        await formulario(request, "admin")
        from asistente.infrastructure.telegram.client import TelegramClient

        actual = vigente(request)
        destino = RUTA + "/configuracion?"
        token, chat = actual.telegram_bot_token.get_secret_value(), actual.telegram_chat_id.strip()
        if not token or not chat or not actual.meta_moderacion_enabled or not actual.public_base_url.strip().lower().startswith("https://"):
            return RedirectResponse(destino + urlencode({"error": "Aplicá la configuración de Telegram y activá la moderación antes de probar los botones."}), status_code=303)
        cliente = TelegramClient(token, chat)
        try:
            mensaje_id, motivo = await cliente.enviar_con_botones(
                "Prueba de botones del Asistente IA. Ningún botón modifica comentarios reales.",
                [[("🙈 Ocultar", "prueba:ocultar"), ("🗑 Eliminar", "prueba:eliminar")],
                 [("✅ Falsa alarma", "prueba:falsa")]],
            )
        finally:
            await cliente.close()
        if mensaje_id is not None:
            return RedirectResponse(destino + urlencode({"aviso": "Botones de prueba enviados. Pulsalos en Telegram para comprobar la respuesta."}), status_code=303)
        return RedirectResponse(destino + urlencode({"error": f"Telegram no aceptó la prueba ({motivo})."}), status_code=303)

    @router.get("/admin/chat")
    async def chat_get(request: Request, s: SesionVista = Depends(sesion_actual)):
        app_prueba, motivo = await aplicacion_de_prueba(request)
        conversacion = secrets.token_hex(6)
        return HTMLResponse(admin_vistas.vista_chat(s, conversacion, app_prueba is not None, motivo))

    @router.post("/admin/api/chat")
    async def chat_post(request: Request):
        s, d = await formulario(request)
        conversacion, texto = d.get("conversacion", ""), d.get("texto", "").strip()
        if not re.fullmatch(r"[a-f0-9]{8,32}", conversacion) or not texto:
            return JSONResponse({"error": "Mensaje inválido."}, status_code=400)
        app_prueba, motivo = await aplicacion_de_prueba(request)
        if app_prueba is None:
            return JSONResponse({"error": motivo}, status_code=409)
        from asistente.application.messages import IncomingMessage
        from asistente.infrastructure.atribucion import contexto_origen
        from asistente.interfaces.atribucion import atribuir_respuesta

        clave = f"prueba:{s['usuario']}:{conversacion}"
        try:
            with contexto_origen("consola"):
                respuesta = await asyncio.wait_for(
                    app_prueba.agent.responder(IncomingMessage(clave, clave, texto[:1000])), timeout=60,
                )
            respuesta = atribuir_respuesta(respuesta, "consola")
        except Exception as exc:
            log.warning("Falló el chat de prueba (%s)", type(exc).__name__)
            return JSONResponse({"error": "El asistente no pudo responder (tiempo agotado o error)."}, status_code=502)
        return JSONResponse({
            "texto": respuesta.texto,
            "opciones": [{"titulo": o.titulo, "valor": o.valor, "url": o.url} for o in respuesta.opciones],
        })

    @router.get("/admin/usuarios")
    async def usuarios_get(request: Request, s: SesionVista = Depends(sesion_admin)):
        users = persistente(request); filas=[]
        for u in await users.listar(): filas.append({'usuario':u['usuario'],'rol':u['rol'],'activo':u['activo'],'ultimo_ingreso':str(u['ultimo_ingreso'] or '')})
        return HTMLResponse(admin_vistas.vista_usuarios(s,filas))

    @router.post("/admin/usuarios/crear")
    async def usuarios_crear(request: Request):
        _,d=await formulario(request,'admin'); users = persistente(request)
        nombre = d.get('usuario','').strip()
        if len(d.get('clave',''))<MIN_CLAVE or (token and hmac.compare_digest(d.get('clave','').encode(), token.encode())) or d.get('rol') not in ('admin','editor') or not re.fullmatch(r'[A-Za-z0-9_.@-]{1,64}', nombre): return HTMLResponse('Datos inválidos.',status_code=400)
        await users.crear(nombre,d['clave'],d['rol']); log.info('alta usuario')
        return RedirectResponse('/admin/usuarios',status_code=303)

    @router.post("/admin/usuarios/desactivar")
    async def usuarios_desactivar(request: Request):
        _,d=await formulario(request,'admin'); users = persistente(request)
        todos = await users.listar()
        objetivo = d.get('usuario','')
        cuenta = next((u for u in todos if u['usuario'] == objetivo), None)
        if cuenta and cuenta['activo'] and cuenta['rol'] == 'admin' and sum(u['activo'] and u['rol'] == 'admin' for u in todos) <= 1: raise HTTPException(400)
        await users.desactivar(objetivo); log.info('baja usuario'); return RedirectResponse('/admin/usuarios',status_code=303)

    @router.post("/admin/usuarios/reiniciar")
    async def usuarios_reiniciar(request: Request):
        _,d=await formulario(request,'admin'); users = persistente(request)
        clave = d.get("clave", "")
        if len(clave) < MIN_CLAVE or (token and hmac.compare_digest(clave.encode(), token.encode())):
            raise HTTPException(400)
        await users.cambiar_clave(d.get("usuario", ""), clave, reactivar=True)
        return RedirectResponse("/admin/usuarios", status_code=303)

    return router
