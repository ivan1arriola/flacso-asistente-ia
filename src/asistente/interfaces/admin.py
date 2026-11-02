"""Panel para administrar las palabras clave de los comentarios.

HTML en el servidor, sin dependencias nuevas. Sin `ADMIN_TOKEN` (mínimo 32 caracteres) o sin base
persistente, todas las rutas responden 404. No depende de que Instagram esté activo. Entrada con el token, cookie firmada HttpOnly/SameSite y CSRF.
"""

import asyncio
import hashlib
import hmac
import secrets
import time
from html import escape
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from asistente.application.comentarios import RESPUESTAS_PERMITIDAS, validar_disparador
from asistente.config import Settings
from asistente.domain.comentarios import Disparador, resolver
from asistente.infrastructure.meta.comentarios import DisparadorStore

COOKIE = "admin_sesion"
DURACION = 8 * 3600
RUTA = "/admin/palabras"

# Qué parámetro completa el campo «Programa o tema» en cada respuesta.
_PARAMETRO = {
    "ficha_programa": "programa", "contacto": "programa", "buscar_programas": "consulta",
    "eventos": "consulta", "preguntas_frecuentes": "consulta", "convenios": "institucion",
    "proximas_convocatorias": None,
}
_CON_TIPO = {"ficha_programa", "buscar_programas", "proximas_convocatorias", "contacto"}
_TIPOS = ("cualquiera", "maestria", "diploma", "diplomado", "especializacion", "seminario")

_CSS = ("body{font:16px system-ui,sans-serif;max-width:900px;margin:0 auto;padding:16px}"
        "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ddd;padding:6px;text-align:left}"
        "input,select{padding:6px;margin:2px 0;max-width:100%}label{display:block;margin-top:8px}"
        "button{padding:6px 12px}.ok{color:#0a6b2d}.error{color:#b00020}fieldset{margin:16px 0}")


async def _leer_form(request: Request) -> dict[str, str]:
    """Formulario urlencoded sin dependencias extra y con tope de tamaño."""
    cuerpo = await request.body()
    if len(cuerpo) > 64 * 1024:
        raise HTTPException(413)
    return {k: v[0] for k, v in parse_qs(cuerpo.decode("utf-8", "replace"), keep_blank_values=True).items()}


def _firmar(clave: str, texto: str) -> str:
    return hmac.new(clave.encode(), texto.encode(), hashlib.sha256).hexdigest()


def _pagina(titulo: str, cuerpo: str) -> HTMLResponse:
    html = (f"<!doctype html><html lang='es'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<meta name='robots' content='noindex'><title>{escape(titulo)}</title><style>{_CSS}</style></head>"
            f"<body><h1>{escape(titulo)}</h1>{cuerpo}</body></html>")
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})


def crear_router(settings: Settings) -> APIRouter:
    router = APIRouter()
    token = settings.admin_token.get_secret_value()

    def disponible(request: Request) -> DisparadorStore:
        """El almacén de la integración Meta si existe; si no, uno propio sobre la misma base."""
        if len(token) < 32:
            raise HTTPException(404)
        activo = getattr(request.app.state, "runtime", None)
        if activo is not None and activo.disparadores is not None:
            return activo.disparadores
        url = settings.database_url
        if not url or ":memory:" in url:
            raise HTTPException(404)
        if getattr(request.app.state, "admin_disparadores", None) is None:
            request.app.state.admin_disparadores = DisparadorStore(url)
        return request.app.state.admin_disparadores

    def sesion_valida(request: Request) -> str | None:
        valor = request.cookies.get(COOKIE, "")
        partes = valor.split(".")
        if len(partes) != 3 or not partes[0].isdigit() or int(partes[0]) < time.time():
            return None
        if not hmac.compare_digest(partes[2], _firmar(token, f"{partes[0]}.{partes[1]}")):
            return None
        return valor

    def csrf_de(sesion: str) -> str:
        return _firmar(token, "csrf." + sesion)

    def exigir(request: Request) -> str:
        sesion = sesion_valida(request)
        if sesion is None:
            raise HTTPException(303, headers={"Location": RUTA + "/entrar"})
        return sesion

    async def formulario(request: Request) -> tuple[str, dict]:
        sesion = exigir(request)
        datos = await _leer_form(request)
        if not hmac.compare_digest(datos.get("csrf", ""), csrf_de(sesion)):
            raise HTTPException(403, "Formulario vencido o inválido.")
        return sesion, datos

    @router.get(RUTA + "/entrar", response_class=HTMLResponse)
    async def entrar(request: Request):
        disponible(request)
        return _pagina("Palabras clave", "<form method='post'><label>Clave de administración"
                       "<input type='password' name='token' autocomplete='current-password' required></label>"
                       "<button>Entrar</button></form>")

    @router.post(RUTA + "/entrar")
    async def entrar_post(request: Request):
        disponible(request)
        enviado = (await _leer_form(request)).get("token", "")
        if not hmac.compare_digest(enviado.encode(), token.encode()):
            await asyncio.sleep(1)  # frena la fuerza bruta
            return _pagina("Palabras clave", "<p class='error'>Clave incorrecta.</p>"
                           f"<p><a href='{RUTA}/entrar'>Volver</a></p>")
        vence = str(int(time.time()) + DURACION)
        azar = secrets.token_hex(8)
        respuesta = RedirectResponse(RUTA, status_code=303)
        respuesta.set_cookie(COOKIE, f"{vence}.{azar}.{_firmar(token, f'{vence}.{azar}')}", max_age=DURACION,
                             httponly=True, secure=True, samesite="strict", path="/admin")
        return respuesta

    @router.post(RUTA + "/salir")
    async def salir(request: Request):
        disponible(request)
        await formulario(request)
        respuesta = RedirectResponse(RUTA + "/entrar", status_code=303)
        respuesta.delete_cookie(COOKIE, path="/admin")
        return respuesta

    def _fila(d: Disparador, csrf: str) -> str:
        destino = ", ".join(f"{k}: {v}" for k, v in d.parametros.items()) or "—"
        accion = lambda ruta, texto: (  # noqa: E731
            f"<form method='post' action='{RUTA}/{ruta}' style='display:inline'>"
            f"<input type='hidden' name='csrf' value='{csrf}'><input type='hidden' name='id' value='{escape(d.id)}'>"
            f"<button>{texto}</button></form>")
        return (f"<tr><td>{escape(d.id)}</td><td>{escape(', '.join(d.palabras) or '(por defecto)')}</td>"
                f"<td>{escape(d.respuesta)}<br><small>{escape(destino)}</small></td>"
                f"<td>{escape(d.publicacion or 'todas')}</td><td>{'Sí' if d.activo else 'No'}</td>"
                f"<td>{accion('alternar', 'Desactivar' if d.activo else 'Activar')} {accion('quitar', 'Quitar')}</td></tr>")

    @router.get(RUTA, response_class=HTMLResponse)
    async def listado(request: Request, mensaje: str = "", error: str = "", probar: str = "", publicacion: str = ""):
        store = disponible(request)
        csrf = csrf_de(exigir(request))
        todas = await store.listar()
        resultado = ""
        if probar:
            d = resolver(probar, publicacion, todas)
            resultado = ("<p><b>Resultado:</b> " + escape(d.accion) +
                         (f" → {escape(d.disparador.id)}" if d.disparador else "") + "</p>")
        opciones = "".join(f"<option>{r}</option>" for r in RESPUESTAS_PERMITIDAS)
        tipos = "".join(f"<option>{t}</option>" for t in _TIPOS)
        cuerpo = (
            (f"<p class='ok'>{escape(mensaje)}</p>" if mensaje else "") +
            (f"<p class='error'>{escape(error)}</p>" if error else "") +
            "<table><tr><th>Id</th><th>Palabras</th><th>Responde</th><th>Publicación</th><th>Activa</th><th></th></tr>" +
            "".join(_fila(d, csrf) for d in todas) + ("" if todas else "<tr><td colspan=6>Todavía no hay palabras clave.</td></tr>") +
            "</table>"
            f"<fieldset><legend>Agregar o reemplazar</legend><form method='post' action='{RUTA}/guardar'>"
            f"<input type='hidden' name='csrf' value='{csrf}'>"
            "<label>Identificador<input name='id' required maxlength='64' pattern='[a-z0-9_-]+'></label>"
            "<label>Palabras clave (separadas por coma; vacío = programa por defecto de la publicación)"
            "<input name='palabras' size='50'></label>"
            f"<label>Respuesta<select name='respuesta'>{opciones}</select></label>"
            "<label>Programa o tema<input name='objetivo' size='50'></label>"
            f"<label>Tipo<select name='tipo'>{tipos}</select></label>"
            "<label>ID de la publicación (vacío = todas)<input name='publicacion'></label>"
            "<button>Guardar</button></form></fieldset>"
            f"<fieldset><legend>Probar un comentario (no envía nada)</legend><form method='get' action='{RUTA}'>"
            f"<label>Comentario<input name='probar' value='{escape(probar)}' size='40'></label>"
            f"<label>Publicación<input name='publicacion' value='{escape(publicacion)}'></label>"
            f"<button>Probar</button></form>{resultado}</fieldset>"
            f"<form method='post' action='{RUTA}/salir'><input type='hidden' name='csrf' value='{csrf}'>"
            "<button>Salir</button></form>"
        )
        return _pagina("Palabras clave de comentarios", cuerpo)

    def volver(mensaje: str = "", error: str = "") -> RedirectResponse:
        from urllib.parse import urlencode

        return RedirectResponse(RUTA + "?" + urlencode({"mensaje": mensaje, "error": error}), status_code=303)

    @router.post(RUTA + "/guardar")
    async def guardar(request: Request):
        store = disponible(request)
        _, datos = await formulario(request)
        respuesta = datos.get("respuesta", "")
        parametros = {}
        clave = _PARAMETRO.get(respuesta)
        if clave and datos.get("objetivo", "").strip():
            parametros[clave] = datos["objetivo"].strip()
        if respuesta in _CON_TIPO and datos.get("tipo", "cualquiera") != "cualquiera":
            parametros["tipo"] = datos["tipo"]
        d = Disparador(
            datos.get("id", "").strip(),
            tuple(p.strip() for p in datos.get("palabras", "").split(",") if p.strip()),
            respuesta, parametros, datos.get("publicacion", "").strip(),
        )
        if motivo := validar_disparador(d):
            return volver(error=motivo)
        await store.guardar(d)
        return volver(mensaje="Guardada.")

    @router.post(RUTA + "/quitar")
    async def quitar(request: Request):
        store = disponible(request)
        _, datos = await formulario(request)
        if await store.quitar(datos.get("id", "")):
            return volver(mensaje="Quitada.")
        return volver(error="No existe.")

    @router.post(RUTA + "/alternar")
    async def alternar(request: Request):
        store = disponible(request)
        _, datos = await formulario(request)
        actual = next((d for d in await store.listar() if d.id == datos.get("id", "")), None)
        if actual is None:
            return volver(error="No existe.")
        from dataclasses import replace

        await store.guardar(replace(actual, activo=not actual.activo))
        return volver(mensaje="Actualizada.")

    return router
