"""Coordina el transporte externo sin introducir sus detalles en el chat."""

import asyncio
import logging
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from asistente.application.messages import IncomingMessage
from asistente.application.respuesta import Opcion
from asistente.infrastructure.atribucion import contexto_origen
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.atribucion import atribuir_respuesta
from asistente.interfaces.presentacion import (
    MensajeBotones, MensajeLista, MensajeRespuestasRapidas, MensajeTexto, presentador_de,
)

log = logging.getLogger(__name__)
_TIPOS = {t.__name__: t for t in (MensajeTexto, MensajeBotones, MensajeLista, MensajeRespuestasRapidas)}


def codificar(mensaje) -> dict:
    return {'tipo': type(mensaje).__name__, **asdict(mensaje)}


def decodificar(datos: dict):
    tipo = _TIPOS[datos['tipo']]
    args = {k: v for k, v in datos.items() if k != 'tipo'}
    for campo in ('opciones', 'elementos'):
        if campo in args:
            args[campo] = tuple(Opcion(**o) for o in args[campo])
    return tipo(**args)


class ConsumidorMeta:
    def __init__(self, chat, store: MetaEventStore, clientes: dict, *, enviar: bool = False,
                 ahora=lambda: datetime.now(UTC), pausa: float = 0.25, procesamiento_timeout: float = 180):
        self.chat, self.store, self.clientes = chat, store, clientes
        self.enviar, self.ahora, self.pausa = enviar, ahora, pausa
        self._tarea = None
        self._recuperacion_pendiente = False
        self.procesamiento_timeout = procesamiento_timeout

    def iniciar(self):
        if self._tarea is None:
            self._tarea = asyncio.create_task(self._bucle())

    def activo(self) -> bool:
        return self._tarea is not None and not self._tarea.done()

    def _vigente(self, evento) -> bool:
        diferencia = self.ahora() - evento.occurred_at
        return -timedelta(minutes=5) <= diferencia < timedelta(hours=24)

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
        preparado = await self.store.siguiente_preparado()
        if preparado is not None:
            await self._entregar(preparado)
            return True
        evento = await self.store.reclamar()
        if evento is None:
            return False
        if not self._vigente(evento):
            await self.store.marcar(evento.key, 'expired', 'outside_window')
            return True
        try:
            with contexto_origen(evento.channel):
                respuesta = await asyncio.wait_for(self.chat.responder(IncomingMessage(
                    conversation_id=evento.conversation_id, user_id=evento.user_id, text=evento.text,
                )), timeout=self.procesamiento_timeout)
            respuesta = atribuir_respuesta(respuesta, evento.channel)
            mensajes = presentador_de(evento.channel).presentar(respuesta)
            # La plantilla genérica Graph no tiene texto introductorio propio.
            partes = []
            for mensaje in mensajes:
                if isinstance(mensaje, MensajeLista) and mensaje.texto:
                    partes.append(MensajeTexto(mensaje.texto))
                    mensaje = MensajeLista('', mensaje.elementos)
                partes.append(mensaje)
            await self.store.preparar(evento.key, [codificar(m) for m in partes])
        except Exception as exc:
            log.warning('Procesamiento Meta requiere revisión (%s)', type(exc).__name__)
            await self.store.marcar(evento.key, 'review', 'processing_failed')
        return True

    async def _entregar(self, evento):
        for parte in await self.store.partes(evento.key):
            if parte['status'] != 'pending':
                continue
            if not self._vigente(evento):
                await self.store.marcar(evento.key, 'expired', 'outside_window')
                return
            if not await self.store.reservar_parte(evento.key, parte['parte']):
                continue
            if not self.enviar:
                await self.store.resultado_parte(evento.key, parte['parte'], 'simulada')
                continue
            try:
                cliente = self.clientes[evento.channel]
                resultado = await cliente.enviar(evento.user_id, decodificar(parte['mensaje']))
            except Exception:
                # Una excepción local después de reservar no prueba que Meta no recibió el envío.
                await self.store.resultado_parte(evento.key, parte['parte'], 'incierta')
                return
            await self.store.resultado_parte(
                evento.key, parte['parte'], resultado.estado, resultado.message_id,
            )
            if resultado.estado != 'enviada':
                return

    async def _bucle(self):
        while True:
            try:
                hubo_trabajo = await self.paso()
            except Exception as exc:
                log.warning('Consumidor Meta detenido temporalmente (%s)', type(exc).__name__)
                hubo_trabajo = False
            if not hubo_trabajo:
                await asyncio.sleep(self.pausa)

    async def close(self):
        if self._tarea is not None:
            self._tarea.cancel()
            try:
                await self._tarea
            except asyncio.CancelledError:
                pass
            self._tarea = None
