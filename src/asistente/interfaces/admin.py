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

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from pydantic import SecretStr

from asistente.application.comentarios import validar_disparador
from asistente.config import EDITABLES, Settings, valor_visible
from asistente.domain.comentarios import Disparador, resolver
from asistente.infrastructure.meta.admin_usuarios import MIN_CLAVE, AdminUsuarioStore, hash_clave, verificar_clave
from asistente.infrastructure.meta.comentarios import ComentarioStore, DisparadorStore
from asistente.domain.programas import Categoria
from asistente.infrastructure.meta.publicaciones import PublicacionStore, codigo_de_publicacion
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces import admin_vistas
from asistente.interfaces.admin_vistas import CampoConfig, SesionVista, vista_configuracion
from asistente.infrastructure.wordpress.api import WordPressApi
from asistente.infrastructure.wordpress.programas import WordPressProgramasRepository

log = logging.getLogger(__name__)
COOKIE = "admin_sesion"
DURACION = 8 * 3600
RUTA = "/admin"
_PARAMETRO = {"ficha_programa": "programa", "contacto": "programa", "buscar_programas": "consulta", "eventos": "consulta", "preguntas_frecuentes": "consulta", "convenios": "institucion"}
_CON_TIPO = {"ficha_programa", "buscar_programas", "proximas_convocatorias", "contacto"}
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


async def _leer_form_multiple(request: Request) -> dict[str, list[str]]:
    """Como `_leer_form`, pero conserva todos los valores de un campo (casillas de verificación)."""
    cuerpo = await request.body()
    if len(cuerpo) > 64 * 1024:
        raise HTTPException(413)
    return parse_qs(cuerpo.decode("utf-8", "replace"), keep_blank_values=True)


def _codificar(valor: str) -> str:
    return urlsafe_b64encode(valor.encode()).decode().rstrip("=")


def _decodificar(valor: str) -> str:
    return urlsafe_b64decode(valor + "=" * (-len(valor) % 4)).decode()


def _hash(token: str, payload: str) -> str:
    return hmac.new(token.encode(), payload.encode(), hashlib.sha256).hexdigest()


def _pagina(titulo: str, contenido: str) -> HTMLResponse:
    # Página mínima para mensajes de bloqueo, sin pasar por las vistas.
    return HTMLResponse(f"<!doctype html><html lang='es'><meta charset='utf-8'><title>{escape(titulo)}</title><body><h1>{escape(titulo)}</h1>{contenido}</body></html>", headers={"Cache-Control": "no-store"})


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
        runtime = getattr(estado, "runtime", None)
        disparadores = getattr(runtime, "disparadores", None) if runtime else None
        if disparadores is None:
            if getattr(estado, "admin_disparadores", None) is None:
                estado.admin_disparadores = DisparadorStore(settings.database_url)
            disparadores = estado.admin_disparadores
        return estado.admin_usuarios, disparadores

    async def exigir_panel_activo(request: Request):
        usuarios, _ = persistente(request)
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
        users, _ = persistente(request)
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

    async def sesion_actual(request: Request) -> SesionVista:
        s = await exigir(request)
        return SesionVista(s["usuario"], s["rol"], s["csrf"])

    async def sesion_admin(request: Request) -> SesionVista:
        s = await exigir(request, "admin")
        return SesionVista(s["usuario"], s["rol"], s["csrf"])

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
        r = RedirectResponse(RUTA + ("/clave" if cambio else "/palabras"), status_code=303)
        r.set_cookie(COOKIE, f"{payload}.{_hash(firma, payload)}.v2", max_age=DURACION, httponly=True, secure=seguro(request), samesite="strict", path="/admin")
        return r

    def volver(aviso="", error=""):
        return RedirectResponse(RUTA + "/palabras?" + urlencode({"aviso": aviso, "error": error}), status_code=303)

    @router.get("/admin/static/admin.css")
    async def css():
        return Response(_estatico("admin.css"), media_type="text/css", headers={"Cache-Control": "public, max-age=60"})

    @router.get("/admin/static/admin.js")
    async def js():
        return Response(_estatico("admin.js"), media_type="application/javascript", headers={"Cache-Control": "public, max-age=60"})

    @router.get("/admin")
    async def raiz():
        return RedirectResponse(RUTA + "/estado", status_code=302)

    @router.get("/admin/entrar", response_class=HTMLResponse)
    async def entrar(request: Request):
        persistente(request)
        return HTMLResponse(admin_vistas.vista_login())

    @router.post("/admin/entrar")
    async def entrar_post(request: Request):
        usuarios, _ = persistente(request)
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
        s, d = await formulario(request); usuarios, _ = persistente(request)
        hash_previo = s["hash_clave"]
        if not await _verificar_clave_limitada(d.get('actual',''), hash_previo) or len(d.get('nueva','')) < MIN_CLAVE or d.get('nueva') != d.get('repetir') or (token and hmac.compare_digest(d.get('nueva','').encode(), token.encode())):
            html = admin_vistas.vista_cambiar_clave(SesionVista(s["usuario"], s["rol"], s["csrf"]), f"La clave debe tener al menos {MIN_CLAVE} caracteres y coincidir.")
            return HTMLResponse(html, status_code=400)
        hash_nuevo = await usuarios.cambiar_clave(s["usuario"], d["nueva"], hash_previo=hash_previo)
        if hash_nuevo is None:
            return RedirectResponse(RUTA + "/entrar", status_code=303)
        return cookie(request, s["usuario"], hash_nuevo)

    async def publicaciones(request: Request, espera: float = 20) -> tuple[list, str]:
        """Publicaciones de la cuenta de Instagram, con caché de 5 minutos. Devuelve (lista, motivo del error)."""
        from asistente.infrastructure.meta.client import MetaClient
        from asistente.infrastructure.meta.models import MetaCuenta

        actual = vigente(request)
        cuenta_id = actual.meta_instagram_account_id
        acceso = actual.meta_instagram_access_token.get_secret_value()
        secreto = actual.meta_instagram_app_secret.get_secret_value()
        if not (cuenta_id and acceso and actual.meta_graph_api_version):
            return [], ("Para elegir una publicación, cargá en Configuración el ID de la cuenta, el token de "
                        "acceso y la versión de Graph de Instagram.")
        huella = (cuenta_id, acceso, secreto, actual.meta_graph_api_version)
        guardada = getattr(request.app.state, "admin_publicaciones", None)
        if guardada and guardada[0] == huella and time.monotonic() - guardada[1] < 300:
            return guardada[2], ""
        cliente = MetaClient(MetaCuenta("instagram", cuenta_id, acceso, secreto, "", actual.meta_graph_api_version))
        try:
            lista, codigo = await asyncio.wait_for(cliente.listar_publicaciones(), timeout=espera)
        except Exception:
            lista, codigo = [], "timeout"
        finally:
            await cliente.close()
        if codigo:
            return [], f"Instagram no devolvió las publicaciones ({codigo}). Revisá el token y los permisos, o escribí el ID a mano."
        request.app.state.admin_publicaciones = (huella, time.monotonic(), lista)
        return lista, ""

    def nombre_corto(p) -> str:
        titulo = " ".join(p.titulo.split())
        return (titulo[:70] + "…") if len(titulo) > 70 else (titulo or "(sin epígrafe)")

    @router.get("/admin/api/publicaciones")
    async def api_publicaciones(request: Request, q: str = ""):
        await exigir(request)
        lista, motivo = await publicaciones(request)
        if motivo:
            return JSONResponse({"error": motivo, "publicaciones": []})
        aguja = q.casefold().strip()
        elegidas = [p for p in lista if not aguja or aguja in p.titulo.casefold()
                    or aguja in p.permalink.casefold() or aguja in p.id][:15]
        return JSONResponse({"publicaciones": [
            {"id": p.id, "titulo": " ".join(p.titulo.split())[:160], "fecha": p.fecha[:10], "enlace": p.permalink, "tipo": p.tipo}
            for p in elegidas
        ]})

    @router.get("/admin/palabras")
    async def palabras(request: Request, probar: str = "", publicacion: str = "", aviso: str = "", error: str = "",
                       s: SesionVista = Depends(sesion_actual)):
        _, store = persistente(request); filas = await store.listar()
        nombres: dict[str, str] = {}
        if any(f.publicacion for f in filas):
            lista, _ = await publicaciones(request, espera=6)
            nombres = {p.id: f"{nombre_corto(p)} ({p.fecha[:10]})" for p in lista}
        result = ""
        if probar:
            d = resolver(probar, publicacion, filas)
            result = d.accion + (f" → {d.disparador.id}" if d.disparador else "")
        vista = admin_vistas.vista_palabras(s, filas, probar, publicacion, result, aviso, error,
                       nombres_publicaciones=nombres)
        return HTMLResponse(vista)

    @router.post("/admin/palabras/guardar")
    async def guardar(request: Request):
        s, d = await formulario(request); _, store = persistente(request)
        respuesta=d.get('respuesta',''); parametros={}; clave=_PARAMETRO.get(respuesta)
        if respuesta=='elegir_programa':
            parametros['programas']=[x.strip() for x in d.get('objetivo','').split(';') if x.strip()]
        elif clave and d.get('objetivo','').strip(): parametros[clave]=d['objetivo'].strip()
        if respuesta in _CON_TIPO and d.get('tipo','cualquiera')!='cualquiera': parametros['tipo']=d['tipo']
        publicacion = d.get('publicacion','').strip()
        # Los IDs de publicaciones, historias y anuncios se guardan directamente.
        if publicacion and not re.fullmatch(r"[0-9]+(?:_[0-9]+)?", publicacion):
            codigo = codigo_de_publicacion(publicacion)
            lista, _ = await publicaciones(request) if codigo else ([], '')
            hallada = next((p for p in lista if codigo and codigo_de_publicacion(p.permalink, solo_enlace=True) == codigo), None)
            if hallada is not None:
                publicacion = hallada.id
            elif not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", publicacion):
                return volver(error='No encontré esa publicación entre las de la cuenta. Elegila de la lista '
                                    'o escribí el ID de la publicación, historia o anuncio, o el código ref del anuncio.')
        item=Disparador(d.get('id','').strip(), tuple(x.strip() for x in d.get('palabras','').split(',') if x.strip()), respuesta, parametros, publicacion)
        if motivo:=validar_disparador(item): return volver(error=motivo)
        await store.guardar(item); return volver(aviso='Guardada.')

    @router.post("/admin/palabras/alternar")
    async def alternar(request: Request):
        _, d = await formulario(request); _, store = persistente(request)
        actual=next((x for x in await store.listar() if x.id==d.get('id')),None)
        if actual is None: return volver(error='No existe.')
        from dataclasses import replace
        await store.guardar(replace(actual,activo=not actual.activo)); return volver(aviso='Actualizada.')

    @router.post("/admin/palabras/quitar")
    async def quitar(request: Request):
        _, d=await formulario(request); _,store=persistente(request)
        ok = await store.quitar(d.get('id',''))
        return volver(aviso='Quitada.' if ok else '', error='' if ok else 'No existe.')

    def estado_ia(request: Request):
        """Estado de Gemini del servicio en ejecución, o None si no hay integración activa."""
        activo = getattr(request.app.state, "runtime", None)
        salud = getattr(getattr(activo, "aplicacion", None), "salud", None)
        return salud.estado() if salud is not None else None

    @router.get("/admin/estado")
    async def estado(request: Request, s: SesionVista = Depends(sesion_actual)):
        meta_store, comentario_store=bandejas(request)
        mensajes=await meta_store.recuentos(); rm=await meta_store.revisiones()
        comentarios=await comentario_store.recuentos() if comentario_store else {}; rc=await comentario_store.revisiones() if comentario_store else []
        return HTMLResponse(admin_vistas.vista_estado(s,comentarios,mensajes,rc,rm,ia=estado_ia(request)))

    @router.post("/admin/estado/cerrar")
    async def cerrar(request: Request):
        s,d=await formulario(request,'admin'); meta_store, comentario_store=bandejas(request); cerrado=False
        cerrado=await (meta_store.cerrar_revision(d.get('clave_evento','')) if d.get('tipo')=='mensaje' else comentario_store.cerrar_revision(d.get('clave_evento','')) if d.get('tipo')=='comentario' and comentario_store else asyncio.sleep(0,result=False))
        logging.getLogger('asistente.admin').info('cierre de revisión: %s', 'resuelta' if cerrado else 'sin cambios')
        return RedirectResponse('/admin/estado',status_code=303)

    def vigente(request: Request) -> Settings:
        config = getattr(request.app.state, "config", None)
        if config is not None:
            return config.efectivos
        return getattr(request.app.state, "settings", settings)

    @router.get("/admin/configuracion")
    async def configuracion(request: Request, aviso: str = "", error: str = "", s: SesionVista = Depends(sesion_actual)):
        actual, config = vigente(request), getattr(request.app.state, "config", None)
        campos = [
            CampoConfig(k, e.grupo, e.tipo, valor_visible(actual, k),
                        config.origen(k) if config else ".env", e.opciones)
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
            elif f"v__{k}" in d and d[f"v__{k}"].strip() != valor_visible(actual, k):
                valores[k] = d[f"v__{k}"].strip()
        motivo = await config.aplicar(valores, restaurar, s["usuario"], d.get("confirmacion", ""))
        destino = RUTA + "/configuracion?" + urlencode({"error": motivo} if motivo else {"aviso": "Configuración aplicada."})
        return RedirectResponse(destino, status_code=303)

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

    def api_compartida(request: Request) -> WordPressApi:
        """La `WordPressApi` del runtime; sin runtime (panel solo), una propia que cierra la app."""
        runtime = getattr(request.app.state, 'runtime', None)
        api = getattr(getattr(runtime, 'aplicacion', None), 'api', None)
        if api is None:
            api = getattr(request.app.state, 'admin_wordpress_api', None)
            if api is None:
                api = WordPressApi(settings.wordpress_base_url, database_url=settings.database_url)
                request.app.state.admin_wordpress_api = api
        return api

    def cliente_instagram(request: Request):
        """(cliente de Instagram, motivo): armado con lo ya aplicado. Quien lo pide lo cierra."""
        from asistente.infrastructure.meta.client import MetaClient
        from asistente.infrastructure.meta.models import MetaCuenta

        actual = vigente(request)
        cuenta_id = actual.meta_instagram_account_id
        acceso = actual.meta_instagram_access_token.get_secret_value()
        secreto = actual.meta_instagram_app_secret.get_secret_value()
        if not (cuenta_id and acceso and actual.meta_graph_api_version):
            return None, "Faltan el ID de la cuenta, el token de acceso o la versión de Graph de Instagram."
        return MetaClient(MetaCuenta("instagram", cuenta_id, acceso, secreto, "", actual.meta_graph_api_version)), ""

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
        instagram, motivo = cliente_instagram(request)
        if instagram is None and accion != "reintentar_aviso":
            return RedirectResponse(destino + urlencode({"error": motivo}), status_code=303)
        actual = vigente(request)
        telegram = None
        if actual.telegram_bot_token.get_secret_value() and actual.telegram_chat_id.strip():
            telegram = TelegramClient(actual.telegram_bot_token.get_secret_value(), actual.telegram_chat_id)
        try:
            resultado = await DecisionesModeracion(
                avisos, comentarios, instagram, telegram, permite_eliminar=actual.meta_send_enabled).aplicar(
                comentario_id, accion, f"panel:{s['usuario']}")
        finally:
            if instagram is not None:
                await instagram.close()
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
        users,_=persistente(request); filas=[]
        for u in await users.listar(): filas.append({'usuario':u['usuario'],'rol':u['rol'],'activo':u['activo'],'ultimo_ingreso':str(u['ultimo_ingreso'] or '')})
        return HTMLResponse(admin_vistas.vista_usuarios(s,filas))

    @router.post("/admin/usuarios/crear")
    async def usuarios_crear(request: Request):
        _,d=await formulario(request,'admin'); users,_=persistente(request)
        nombre = d.get('usuario','').strip()
        if len(d.get('clave',''))<MIN_CLAVE or (token and hmac.compare_digest(d.get('clave','').encode(), token.encode())) or d.get('rol') not in ('admin','editor') or not re.fullmatch(r'[A-Za-z0-9_.@-]{1,64}', nombre): return HTMLResponse('Datos inválidos.',status_code=400)
        await users.crear(nombre,d['clave'],d['rol']); log.info('alta usuario')
        return RedirectResponse('/admin/usuarios',status_code=303)

    @router.post("/admin/usuarios/desactivar")
    async def usuarios_desactivar(request: Request):
        _,d=await formulario(request,'admin'); users,_=persistente(request)
        todos = await users.listar()
        objetivo = d.get('usuario','')
        cuenta = next((u for u in todos if u['usuario'] == objetivo), None)
        if cuenta and cuenta['activo'] and cuenta['rol'] == 'admin' and sum(u['activo'] and u['rol'] == 'admin' for u in todos) <= 1: raise HTTPException(400)
        await users.desactivar(objetivo); log.info('baja usuario'); return RedirectResponse('/admin/usuarios',status_code=303)

    @router.post("/admin/usuarios/reiniciar")
    async def usuarios_reiniciar(request: Request):
        _,d=await formulario(request,'admin'); users,_=persistente(request)
        clave = d.get("clave", "")
        if len(clave) < MIN_CLAVE or (token and hmac.compare_digest(clave.encode(), token.encode())):
            raise HTTPException(400)
        await users.cambiar_clave(d.get("usuario", ""), clave, reactivar=True)
        return RedirectResponse("/admin/usuarios", status_code=303)

    # --- Vínculo de publicaciones con programas, seminarios y eventos --------------------------------

    def servicio_publicaciones(request: Request):
        return getattr(getattr(request.app.state, "runtime", None), "publicaciones", None)

    def almacen_publicaciones(request: Request):
        servicio = servicio_publicaciones(request)
        if servicio is not None:
            return servicio.store
        estado = request.app.state
        if getattr(estado, "admin_vinculos", None) is None:
            estado.admin_vinculos = PublicacionStore(settings.database_url)
        return estado.admin_vinculos

    async def vinculables(request: Request):
        """(posgrados, seminarios, eventos) como listas de (id, título); lanza si el sitio no responde."""
        servicio = servicio_publicaciones(request)
        if servicio is not None:
            catalogo, eventos = await servicio.catalogo_y_eventos()
        else:
            from zoneinfo import ZoneInfo

            from asistente.infrastructure.wordpress.eventos import WordPressEventosRepository

            api = api_compartida(request)
            zona = ZoneInfo(settings.timezone)
            catalogo = await WordPressProgramasRepository(api).listar()
            eventos = await WordPressEventosRepository(api, zona).listar(
                texto=None, desde=datetime.now(zona), limite=100)
        return (
            [(p.id, p.nombre) for p in catalogo if p.categoria is Categoria.OFERTA],
            [(p.id, p.nombre) for p in catalogo if p.categoria is Categoria.SEMINARIO],
            [(e.id, e.titulo) for e in eventos],
        )

    @router.get("/admin/publicaciones")
    async def publicaciones_lista(request: Request, filtro: str = "pendientes", aviso: str = "", error: str = "",
                                  s: SesionVista = Depends(sesion_actual)):
        servicio = servicio_publicaciones(request)
        filtro = filtro if filtro in ("pendientes", "etiquetadas", "sin_vinculo") else "pendientes"
        filas = await almacen_publicaciones(request).listar(admin_vistas.estados_del_filtro(filtro))
        return HTMLResponse(admin_vistas.vista_publicaciones(
            s, filas, filtro, servicio is not None,
            servicio.ultimo_error if servicio is not None else "", aviso, error))

    @router.post("/admin/publicaciones/buscar")
    async def publicaciones_buscar(request: Request):
        await formulario(request)
        servicio = servicio_publicaciones(request)
        destino = RUTA + "/publicaciones?"
        if servicio is None:
            return RedirectResponse(destino + urlencode({"error": "Activá «Vincular publicaciones» en Configuración."}),
                                    status_code=303)
        if servicio.ocupado:
            return RedirectResponse(destino + urlencode({"error": "Ya hay una búsqueda en curso."}), status_code=303)
        servicio.lanzar(servicio.buscar_nuevas())
        return RedirectResponse(destino + urlencode({"aviso": "Buscando publicaciones nuevas; los avisos llegan por Telegram."}),
                                status_code=303)

    @router.get("/admin/publicaciones/{publicacion_id}")
    async def publicaciones_editar(request: Request, publicacion_id: str, aviso: str = "", error: str = "",
                                   s: SesionVista = Depends(sesion_actual)):
        fila = await almacen_publicaciones(request).obtener(publicacion_id)
        if fila is None:
            raise HTTPException(404)
        try:
            programas, seminarios, eventos = await vinculables(request)
        except Exception:
            programas = seminarios = eventos = []
            error = error or "No se pudo leer el catálogo del sitio: solo se muestran los vínculos ya guardados."
        return HTMLResponse(admin_vistas.vista_editor_publicacion(
            s, fila, programas, seminarios, eventos, aviso, error))

    @router.post("/admin/publicaciones/{publicacion_id}")
    async def publicaciones_guardar(request: Request, publicacion_id: str):
        actual = await exigir(request)
        datos = await _leer_form_multiple(request)
        if not hmac.compare_digest(datos.get("csrf", [""])[0], actual["csrf"]):
            raise HTTPException(403, "Formulario vencido o inválido.")
        almacen = almacen_publicaciones(request)
        fila = await almacen.obtener(publicacion_id)
        if fila is None:
            raise HTTPException(404)
        destino = f"{RUTA}/publicaciones/{publicacion_id}?"
        try:
            posgrados, seminarios, eventos = await vinculables(request)
        except Exception:
            return RedirectResponse(destino + urlencode({"error": "No se pudo leer el catálogo del sitio. Probá de nuevo."}),
                                    status_code=303)
        # Un evento ya vinculado que dejó de figurar en la lista (pasó) se puede conservar.
        validos = {"programas": {i for i, _ in posgrados} | set(fila["programas"]),
                   "seminarios": {i for i, _ in seminarios} | set(fila["seminarios"]),
                   "eventos": {i for i, _ in eventos} | set(fila["eventos"])}
        elegidos: dict[str, list[int]] = {}
        for tipo, permitidos in validos.items():
            crudos = datos.get(tipo, [])
            if len(crudos) > 50 or not all(re.fullmatch(r"[1-9][0-9]{0,9}", c) and int(c) in permitidos for c in crudos):
                return RedirectResponse(destino + urlencode({"error": "Hay elecciones inválidas o son más de 50."}),
                                        status_code=303)
            elegidos[tipo] = sorted({int(c) for c in crudos})
        servicio = servicio_publicaciones(request)
        if servicio is not None:
            ok = (await servicio.guardar(publicacion_id, elegidos, actual["usuario"])).ok
        else:
            ok = await almacen.guardar(publicacion_id, elegidos, actual["usuario"])
        return RedirectResponse(destino + urlencode({"aviso": "Guardada."} if ok else {"error": "No se pudo guardar."}),
                                status_code=303)

    @router.get('/admin/api/programas')
    async def api_programas(request: Request, q: str=''):
        await exigir(request)
        api = api_compartida(request)
        try:
            programas=await WordPressProgramasRepository(api).listar()
            needle=q.casefold().strip()
            return JSONResponse([{'nombre':p.nombre,'tipo':p.tipo} for p in programas if needle in p.nombre.casefold()][:8])
        except Exception:
            return JSONResponse([])

    return router
