"""Consume los comentarios guardados: manda el privado y, solo si salió bien, responde en el comentario."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from asistente.application.comentarios import Atencion, AtenderComentario, Comentario
from asistente.application.ports import Sesion
from asistente.infrastructure.atribucion import contexto_origen
from asistente.infrastructure.meta.comentarios import ComentarioStore
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.application.formato import dividir_mensajes
from asistente.application.respuesta import Respuesta
from asistente.application.respuestas import vistas
from asistente.interfaces.atribucion import atribuir_respuesta
from asistente.interfaces.meta.rechazos import VigiaRechazos

log = logging.getLogger(__name__)

MAX_PRIVADO = 1000


def texto_privado(respuesta: Respuesta) -> str:
    """Un comentario admite un solo mensaje privado: texto plano con las opciones numeradas debajo.

    La persona contesta con el número («2») y se resuelve con las opciones guardadas en su sesión.
    """
    acciones = [o for o in respuesta.opciones if not o.es_enlace]
    lineas = [f"{i}. {o.titulo}" + (f" ({o.detalle})" if o.detalle else "") for i, o in enumerate(acciones, 1)]
    texto = respuesta.texto
    lineas += [f"{o.titulo}: {o.url}" for o in respuesta.opciones if o.es_enlace and o.url not in texto]
    if lineas:
        texto += "\n\n" + "\n".join(lineas)
        if acciones:
            texto += "\n\n" + vistas.TEXTO_RESPONDER_CON_NUMERO
    return dividir_mensajes(texto, MAX_PRIVADO)[0]


class ConsumidorComentarios:
    def __init__(self, atender: AtenderComentario, store: ComentarioStore, clientes: dict, *,
                 sesiones: SqlSessionStore, enviar: bool = False, ahora=lambda: datetime.now(UTC), pausa: float = 0.25,
                 procesamiento_timeout: float = 180, ventana_horas: float = 24, moderacion=None,
                 cuentas: frozenset[tuple[str, str]] | None = None, vigia: VigiaRechazos | None = None,
                 pausada: bool = False):
        self.pausada = pausada  # freno de emergencia: no se contesta ningún comentario
        self.cuentas = cuentas  # (canal, id de cuenta) del runtime actual; None = sin filtro
        self.atender, self.store, self.clientes = atender, store, clientes
        self.sesiones = sesiones
        self.vigia = vigia or VigiaRechazos()
        self.moderacion = moderacion  # opcional: oculta lo hostil antes de atender
        self.enviar, self.ahora, self.pausa = enviar, ahora, pausa
        self.procesamiento_timeout = procesamiento_timeout
        self.ventana = timedelta(hours=ventana_horas)
        self._tarea = None
        self._recuperacion_pendiente = False
        self._cerrando = False

    def iniciar(self):
        if self._tarea is None:
            self._cerrando = False
            self._tarea = asyncio.create_task(self._bucle())

    def _vigente(self, comentario) -> bool:
        diferencia = self.ahora() - comentario.occurred_at
        return -timedelta(minutes=5) <= diferencia < self.ventana

    async def paso(self) -> bool:
        if self._recuperacion_pendiente:
            await self.store.recuperar_interrumpidos()
            self._recuperacion_pendiente = False
        try:
            return await self._procesar_paso()
        except Exception:
            self._recuperacion_pendiente = True
            raise

    async def _procesar_paso(self) -> bool:
        if self.cuentas is not None:
            await self.store.descartar_ajenos(self.cuentas)
        preparado = await self.store.siguiente_preparado()
        if preparado is not None:
            if self.pausada:  # lo ya preparado tampoco sale: llegaría tarde
                await self.store.marcar(preparado[0].comentario_id, "ignored", "paused")
            else:
                await self._entregar(*preparado)
            return True
        comentario = await self.store.reclamar()
        if comentario is None:
            return False
        if not self._vigente(comentario):
            await self.store.marcar(comentario.comentario_id, "expired", "outside_window")
            return True
        if self.moderacion is not None and await self.moderacion.revisar(
            comentario, self.store, self.clientes.get(comentario.channel)
        ):
            return True
        if self.pausada:
            await self.store.marcar(comentario.comentario_id, "ignored", "paused")
            return True
        # Una persona que vuelve a comentar la misma publicación ya recibió su mensaje privado.
        if await self.store.ya_atendido(comentario.user_id, comentario.publicacion_id, comentario.comentario_id):
            await self.store.marcar(comentario.comentario_id, "ignored", "repeat_commenter")
            return True

        async def preparar(atencion: Atencion, sesion: Sesion) -> None:
            if sesion.estado.informacion is not None:
                await self.store.marcar(comentario.comentario_id, "ignored", "active_dm_order")
                return

            async def guardar_sesion(conn) -> None:
                await self.sesiones.guardar_en(conn, comentario.conversation_id, sesion)

            privado = atribuir_respuesta(atencion.privado, comentario.channel)
            await self.store.preparar(
                comentario.comentario_id, texto_privado(privado), atencion.publico, guardar_sesion=guardar_sesion,
            )

        try:
            with contexto_origen(comentario.channel):
                atencion = await asyncio.wait_for(self.atender.ejecutar(Comentario(
                    comentario_id=comentario.comentario_id, publicacion_id=comentario.publicacion_id,
                    conversation_id=comentario.conversation_id, user_id=comentario.user_id,
                    texto=comentario.texto,
                ), preparar=preparar), timeout=self.procesamiento_timeout)
            if atencion is None:
                await self.store.marcar(comentario.comentario_id, "ignored", "")
        except Exception as exc:
            log.warning("Comentario requiere revisión (%s)", type(exc).__name__)
            await self.store.marcar(comentario.comentario_id, "review", "processing_failed")
        return True

    async def _entregar(self, comentario, estado: dict):
        for parte, texto in (("privado", estado["privado"]), ("publico", estado["publico"])):
            if estado[f"{parte}_status"] != "pending":
                continue
            if not self._vigente(comentario):
                await self.store.marcar(comentario.comentario_id, "expired", "outside_window")
                return
            if not await self.store.reservar(comentario.comentario_id, parte):
                return
            if not self.enviar:
                await self.store.resultado(comentario.comentario_id, parte, "simulada")
                continue
            try:
                cliente = self.clientes[comentario.channel]
                enviar = cliente.responder_privado if parte == "privado" else cliente.responder_publico
                resultado = await enviar(comentario.comentario_id, texto)
            except Exception as exc:
                # Una excepción local después de reservar no prueba que Meta no recibió el envío.
                log.warning("Falló el envío de una respuesta a un comentario (%s)", type(exc).__name__)
                await self.store.resultado(comentario.comentario_id, parte, "incierta")
                return
            await self.store.resultado(comentario.comentario_id, parte, resultado.estado, resultado.codigo)
            await self.vigia.registrar(comentario.channel, "una respuesta a un comentario", resultado)
            if resultado.estado != "enviada":
                return

    async def _bucle(self):
        while not self._cerrando:
            try:
                hubo_trabajo = await self.paso()
            except Exception as exc:
                log.warning("Consumidor de comentarios detenido temporalmente (%s)", type(exc).__name__)
                hubo_trabajo = False
            if not hubo_trabajo:
                await asyncio.sleep(self.pausa)

    async def close(self, espera: float = 10):
        """Deja terminar el paso en curso hasta `espera` s; si no termina lo cancela y, al reiniciar, queda en revisión."""
        if self._tarea is not None:
            self._cerrando = True
            hechas, _ = await asyncio.wait({self._tarea}, timeout=espera)
            if not hechas:
                self._tarea.cancel()
                await asyncio.wait({self._tarea})
            self._tarea = None
