"""Reparte lo que llega del webhook de Telegram: pulsaciones de moderación, de publicaciones y comandos.

Las comprobaciones de chat y de usuario autorizado viven acá, antes de repartir.
"""

import logging
import re

from asistente.interfaces.meta import pausa as pausa_mod
from asistente.interfaces.meta import publicaciones as pub
from asistente.interfaces.meta import silenciadas as sil
from asistente.interfaces.meta.lista_publicaciones import ListaPublicaciones, codigo_en
from asistente.interfaces.meta.menu_publicaciones import MenuPublicaciones
from asistente.interfaces.meta.moderacion import PREFIJO as PREFIJO_MODERACION
from asistente.interfaces.meta.moderacion import dato, texto_no_autorizado

log = logging.getLogger(__name__)
_INTENTO = re.compile(r"[0-9]{1,9}")
TEXTO_FALLO = "Algo falló y no pude completarlo. Mirá con /pendientes cómo quedó antes de repetirlo."
_COMANDO = re.compile(r"/([a-z]+)(?:@\w+)?")
COMANDOS = {
    "pendientes": "Ver lo que espera una decisión",
    "ver": "Ver todas las publicaciones y vincularlas a mano",
    "publicaciones": "Buscar publicaciones nuevas",
    "silenciadas": "Ver las conversaciones silenciadas",
    "pausa": "Pausar todas las respuestas",
    "reanudar": "Volver a responder tras una pausa",
    "estado": "Ver si el asistente está funcionando",
    "ayuda": "Ver qué se puede hacer desde acá",
}
AYUDA = "\n".join([
    "Qué podés hacer desde acá:", "", *(f"/{c}: {d.lower()}" for c, d in COMANDOS.items()), "",
    "Para vincular una publicación, tocá «Elegir» o respondé a su aviso con parte del nombre del programa.",
    "Para abrir una en particular, pegá su enlace de Instagram.",
])


class DespachadorTelegram:
    def __init__(self, telegram, usuarios_autorizados: frozenset[str] = frozenset(), decisiones=None,
                 publicaciones: pub.Publicaciones | None = None, estado=None, silenciadas=None, pausa=None) -> None:
        self._telegram, self._autorizados = telegram, usuarios_autorizados
        self._decisiones, self._publicaciones = decisiones, publicaciones
        self._estado = estado  # función que arma el texto de /estado
        self._silenciadas, self._pausa = silenciadas, pausa
        self._menu = MenuPublicaciones(publicaciones) if publicaciones is not None else None
        self._lista = ListaPublicaciones(publicaciones) if publicaciones is not None else None

    @property
    def secreto(self) -> str:
        return self._telegram.secreto

    async def registrar_webhook(self, url: str) -> tuple[bool, str]:
        ok, motivo = await self._telegram.registrar_webhook(url)
        if ok:
            log.info("Webhook de Telegram registrado")
            con_menu, motivo_menu = await self._telegram.registrar_comandos(COMANDOS)
            if not con_menu:
                log.warning("No se pudo registrar el menú de comandos de Telegram (%s)", motivo_menu)
        else:
            log.warning("No se pudo registrar el webhook de Telegram (%s): los botones no van a responder", motivo)
        return ok, motivo

    def _autorizado(self, usuario_id: str) -> bool:
        return usuario_id in self._autorizados

    async def desde_telegram(self, actualizacion: dict) -> None:
        pulsacion, mensaje = actualizacion.get("callback_query"), actualizacion.get("message")
        try:
            if isinstance(pulsacion, dict):
                await self._pulsacion(actualizacion)
            elif isinstance(mensaje, dict):
                await self._mensaje(mensaje)
        except Exception as exc:  # p. ej. la base caída: que el botón no quede girando sin explicación
            log.warning("Falló un control de Telegram (%s)", type(exc).__name__)
            origen = (pulsacion.get("message") or {}) if isinstance(pulsacion, dict) else mensaje
            if str((origen.get("chat") or {}).get("id", "")) != self._telegram.chat_id:
                return
            if isinstance(pulsacion, dict):
                await self._telegram.responder_pulsacion(str(pulsacion.get("id", "")), TEXTO_FALLO, alerta=True)
            else:
                await self._telegram.enviar(TEXTO_FALLO)

    async def _pulsacion(self, actualizacion: dict) -> None:
        pulsacion = actualizacion["callback_query"]
        mensaje = pulsacion.get("message") or {}
        if str((mensaje.get("chat") or {}).get("id", "")) != self._telegram.chat_id:
            return  # otro chat: se ignora sin responder
        usuario = pulsacion.get("from") or {}
        usuario_id = str(usuario.get("id", ""))
        pulsacion_id = str(pulsacion.get("id", ""))
        prefijo = str(pulsacion.get("data", "")).split(":", 1)[0]
        controles = (PREFIJO_MODERACION, pub.PREFIJO, sil.PREFIJO, pausa_mod.PREFIJO)
        if (self._autorizados or prefijo in controles) and not self._autorizado(usuario_id):
            await self._telegram.responder_pulsacion(pulsacion_id, texto_no_autorizado(usuario_id), alerta=True)
            return
        if prefijo == PREFIJO_MODERACION and self._decisiones is not None:
            await self._decisiones.desde_telegram(actualizacion)
        elif prefijo == pub.PREFIJO and self._publicaciones is not None:
            await self._decidir_publicacion(pulsacion, usuario_id, pulsacion_id, mensaje.get("message_id"))
        elif (servicio := {sil.PREFIJO: self._silenciadas, pausa_mod.PREFIJO: self._pausa}.get(prefijo)) is not None:
            mensaje_id = mensaje.get("message_id")
            respuesta = await servicio.pulsar(
                str(pulsacion.get("data", "")), mensaje_id if isinstance(mensaje_id, int) else None, usuario_id)
            await self._telegram.responder_pulsacion(pulsacion_id, respuesta or "")
        elif prefijo == "prueba":
            await self._telegram.responder_pulsacion(pulsacion_id, "Botón de prueba recibido correctamente.")
        else:
            await self._telegram.responder_pulsacion(pulsacion_id, "")

    async def _decidir_publicacion(self, pulsacion: dict, usuario_id: str, pulsacion_id: str, mensaje_id) -> None:
        datos = str(pulsacion.get("data", ""))
        partes = datos.split(":")
        mensaje_id = mensaje_id if isinstance(mensaje_id, int) else None
        if len(partes) == 3 and partes[1] == "s" and pub.es_media_id(partes[2]):
            respuesta = await self._publicaciones.enviar_siguiente("" if partes[2] == "0" else partes[2])
            await self._telegram.responder_pulsacion(pulsacion_id, respuesta)
            return
        for parte in (self._menu, self._lista):
            if (respuesta := await parte.pulsar(datos, mensaje_id)) is not None:
                await self._telegram.responder_pulsacion(pulsacion_id, respuesta)
                return
        if (len(partes) not in (3, 4) or partes[1] not in ("c", "n") or not pub.es_media_id(partes[2])
                or (len(partes) == 4 and not _INTENTO.fullmatch(partes[3]))):
            await self._telegram.responder_pulsacion(pulsacion_id, "")
            return
        accion = self._publicaciones.confirmar if partes[1] == "c" else self._publicaciones.descartar
        intento = int(partes[3]) if len(partes) == 4 else None  # sin intento: botón de un aviso anterior a esta versión
        resultado = await accion(partes[2], f"telegram:{usuario_id}", intento, mensaje_id)
        await self._telegram.responder_pulsacion(pulsacion_id, resultado.mensaje)

    async def _mensaje(self, mensaje: dict) -> None:
        if str((mensaje.get("chat") or {}).get("id", "")) != self._telegram.chat_id:
            return
        texto = str(mensaje.get("text") or "")
        palabras = texto.split()
        comando = _COMANDO.fullmatch(palabras[0]) if palabras else None
        nombre = "ayuda" if comando and comando[1] == "start" else comando[1] if comando else ""
        respondido = (mensaje.get("reply_to_message") or {}).get("message_id")
        codigo = codigo_en(texto) if comando is None and self._publicaciones is not None else ""
        es_busqueda = bool(palabras) and comando is None and isinstance(respondido, int) and self._menu is not None
        if not codigo and not es_busqueda and (
                nombre not in COMANDOS or (nombre in ("publicaciones", "ver") and self._publicaciones is None)):
            return
        usuario_id = str((mensaje.get("from") or {}).get("id", ""))
        if mensaje.get("sender_chat"):
            await self._telegram.enviar("No autorizado.")
        elif not self._autorizado(usuario_id):
            await self._telegram.enviar(texto_no_autorizado(usuario_id))
        elif codigo:
            if respuesta := await self._publicaciones.abrir_enlace(codigo):
                await self._telegram.enviar(respuesta)
        elif es_busqueda:
            if respuesta := await self._menu.buscar(respondido, texto):
                await self._telegram.enviar(respuesta)
        elif nombre == "publicaciones":
            await self._buscar_publicaciones()
        elif nombre == "ver":
            await self._lista.enviar()
        elif nombre == "pendientes":
            await self._pendientes()
        elif nombre == "silenciadas" and self._silenciadas is not None:
            if respuesta := await self._silenciadas.enviar_siguiente():
                await self._telegram.enviar(respuesta)
        elif nombre in ("pausa", "reanudar") and self._pausa is not None:
            await self._pausa.pedir(nombre == "pausa")
        elif nombre == "estado" and self._estado is not None:
            await self._telegram.enviar(await self._estado())
        else:
            await self._telegram.enviar(AYUDA)

    async def _pendientes(self) -> None:
        comentarios = await self._decisiones.contar_pendientes() if self._decisiones is not None else 0
        publicaciones = await self._publicaciones.store.contar_por_decidir() if self._publicaciones is not None else 0
        botones = []
        if comentarios:
            botones.append([(f"💬 Comentarios ({comentarios})", dato("n", "0"))])
        if publicaciones:
            botones.append([(f"📌 Publicaciones ({publicaciones})", f"{pub.PREFIJO}:s:0")])
        if botones:
            await self._telegram.enviar_con_botones("Esto espera una decisión. Se muestra de a uno.", botones)
        else:
            await self._telegram.enviar("No hay nada pendiente.")

    async def _buscar_publicaciones(self) -> None:
        if self._publicaciones.ocupado:
            await self._telegram.enviar("Ya hay una búsqueda de publicaciones en curso.")
            return
        await self._telegram.enviar("Buscando publicaciones nuevas…")
        self._publicaciones.lanzar(self._buscar())

    async def _buscar(self) -> None:
        try:
            avisos, error = await self._publicaciones.buscar_nuevas()
        except Exception as exc:
            log.warning("Falló la búsqueda manual de publicaciones (%s)", type(exc).__name__)
            avisos, error = 0, "error"
        await self._telegram.enviar(
            f"No pude leer las publicaciones de Instagram ({error})." if error
            else f"Listo: {avisos} publicación(es) nueva(s) para vincular.")
