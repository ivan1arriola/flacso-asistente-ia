"""Reparte lo que llega del webhook de Telegram: pulsaciones de moderación, de publicaciones y comandos.

Las comprobaciones de chat y de usuario autorizado viven acá, antes de repartir.
"""

import logging
import re

from asistente.interfaces.meta import publicaciones as pub
from asistente.interfaces.meta.moderacion import PREFIJO as PREFIJO_MODERACION

log = logging.getLogger(__name__)
_INTENTO = re.compile(r"[0-9]{1,9}")
_COMANDO = re.compile(r"/publicaciones(?:@\w+)?")


class DespachadorTelegram:
    def __init__(self, telegram, usuarios_autorizados: frozenset[str] = frozenset(), decisiones=None,
                 publicaciones: pub.Publicaciones | None = None) -> None:
        self._telegram, self._autorizados = telegram, usuarios_autorizados
        self._decisiones, self._publicaciones = decisiones, publicaciones

    @property
    def secreto(self) -> str:
        return self._telegram.secreto

    async def registrar_webhook(self, url: str) -> tuple[bool, str]:
        ok, motivo = await self._telegram.registrar_webhook(url)
        if ok:
            log.info("Webhook de Telegram registrado")
        else:
            log.warning("No se pudo registrar el webhook de Telegram (%s): los botones no van a responder", motivo)
        return ok, motivo

    def _autorizado(self, usuario_id: str) -> bool:
        return not self._autorizados or usuario_id in self._autorizados

    async def desde_telegram(self, actualizacion: dict) -> None:
        if isinstance(actualizacion.get("callback_query"), dict):
            await self._pulsacion(actualizacion)
        elif isinstance(actualizacion.get("message"), dict):
            await self._mensaje(actualizacion["message"])

    async def _pulsacion(self, actualizacion: dict) -> None:
        pulsacion = actualizacion["callback_query"]
        mensaje = pulsacion.get("message") or {}
        if str((mensaje.get("chat") or {}).get("id", "")) != self._telegram.chat_id:
            return  # otro chat: se ignora sin responder
        usuario = pulsacion.get("from") or {}
        usuario_id = str(usuario.get("id", ""))
        pulsacion_id = str(pulsacion.get("id", ""))
        if not self._autorizado(usuario_id):
            await self._telegram.responder_pulsacion(pulsacion_id, "No estás autorizado/a para decidir.")
            return
        prefijo = str(pulsacion.get("data", "")).split(":", 1)[0]
        if prefijo == PREFIJO_MODERACION and self._decisiones is not None:
            await self._decisiones.desde_telegram(actualizacion)
        elif prefijo == pub.PREFIJO and self._publicaciones is not None:
            await self._decidir_publicacion(pulsacion, usuario, pulsacion_id, mensaje.get("message_id"))
        elif prefijo == "prueba":
            await self._telegram.responder_pulsacion(pulsacion_id, "Botón de prueba recibido correctamente.")
        else:
            await self._telegram.responder_pulsacion(pulsacion_id, "")

    async def _decidir_publicacion(self, pulsacion: dict, usuario: dict, pulsacion_id: str, mensaje_id) -> None:
        partes = str(pulsacion.get("data", "")).split(":")
        quien = str(usuario.get("username") or usuario.get("first_name") or usuario.get("id", ""))[:60]
        if (len(partes) not in (3, 4) or partes[1] not in ("c", "n") or not pub.es_media_id(partes[2])
                or (len(partes) == 4 and not _INTENTO.fullmatch(partes[3]))):
            await self._telegram.responder_pulsacion(pulsacion_id, "")
            return
        accion = self._publicaciones.confirmar if partes[1] == "c" else self._publicaciones.descartar
        intento = int(partes[3]) if len(partes) == 4 else None  # sin intento: botón de un aviso anterior a esta versión
        resultado = await accion(partes[2], quien, intento, mensaje_id if isinstance(mensaje_id, int) else None)
        await self._telegram.responder_pulsacion(pulsacion_id, resultado.mensaje)

    async def _mensaje(self, mensaje: dict) -> None:
        if str((mensaje.get("chat") or {}).get("id", "")) != self._telegram.chat_id:
            return
        palabras = str(mensaje.get("text") or "").split()
        if not palabras or not _COMANDO.fullmatch(palabras[0]) or self._publicaciones is None:
            return
        if not self._autorizado(str((mensaje.get("from") or {}).get("id", ""))):
            await self._telegram.enviar("No autorizado.")
            return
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
