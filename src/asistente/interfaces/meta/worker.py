"""Coordina el transporte externo sin introducir sus detalles en el chat."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta

from asistente.application.clasificacion_publicaciones import clasificar_publicacion
from asistente.application.comentarios import RepositorioDisparadores, resolver_publicacion
from asistente.application.messages import IncomingMessage
from asistente.application.respuesta import Opcion, Respuesta
from asistente.application.respuestas import vistas
from asistente.application.respuestas.parametros import a_tipo
from asistente.application.use_cases.programas import BuscarProgramas, ResolverPrograma
from asistente.domain.comentarios import PEDIDOS_GENERICOS, normalizar
from asistente.domain.ports import FuenteNoDisponible, ProgramasRepository
from asistente.domain.programas import Foco
from asistente.infrastructure.atribucion import contexto_origen
from asistente.infrastructure.meta.models import EventoMeta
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
                 ahora=lambda: datetime.now(UTC), pausa: float = 0.25, procesamiento_timeout: float = 180,
                 disparadores: RepositorioDisparadores | None = None,
                 programas: ProgramasRepository | None = None,
                 clasificar: Callable[[str], Awaitable[list[str]]] | None = None):
        self.chat, self.store, self.clientes = chat, store, clientes
        self.enviar, self.ahora, self.pausa = enviar, ahora, pausa
        self._tarea = None
        self._recuperacion_pendiente = False
        self.procesamiento_timeout = procesamiento_timeout
        self.disparadores, self.programas, self.clasificar = disparadores, programas, clasificar
        self.resolver_programa = ResolverPrograma(BuscarProgramas(programas)) if programas is not None else None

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
                respuesta = await asyncio.wait_for(self._responder(evento), timeout=self.procesamiento_timeout)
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

    async def _responder(self, evento: EventoMeta) -> Respuesta:
        mensaje = IncomingMessage(evento.conversation_id, evento.user_id, evento.text)
        if not evento.referencia_tipo:
            return await self.chat.responder(mensaje)

        async def por_titulo() -> list[str]:
            if not evento.referencia_titulo or self.programas is None:
                return []
            return [p.nombre for p in clasificar_publicacion(evento.referencia_titulo, await self.programas.listar())]

        async def por_id(ident: str) -> list[str]:
            media_id = evento.referencia_post_id if evento.referencia_tipo == 'anuncio' else ident
            return await self.clasificar(media_id) if self.clasificar is not None and media_id else []

        disparadores = await self.disparadores.activos() if self.disparadores is not None else []
        decision = await resolver_publicacion(
            evento.text, evento.referencia_id, disparadores, por_id, desde_mensaje=True,
            ids_alternativos=(evento.referencia_post_id, evento.referencia_ref), por_titulo=por_titulo,
        )
        disparador = decision.disparador
        parametros = disparador.parametros if disparador else {}
        programa = parametros.get('programa', '')
        titulo = ' '.join((programa or evento.referencia_titulo).split())[:500]
        origen = replace(mensaje, text=vistas.origen_referencia(evento.referencia_tipo, titulo))
        sin_texto = not mensaje.text.strip()
        if sin_texto or normalizar(mensaje.text) in PEDIDOS_GENERICOS:
            if programa:
                argumentos = {k: v for k, v in parametros.items() if k in ('programa', 'tipo')}
                return await self.chat.abrir(origen, 'ficha_programa', argumentos)
            if disparador and disparador.respuesta == 'elegir_programa':
                return await self.chat.abrir(origen, disparador.respuesta, parametros)
        if sin_texto:
            respuesta = Respuesta(vistas.TEXTO_REFERENCIA_ACLARAR, vistas.MENU_INICIAL)
            await self.chat.registrar_apertura(origen, respuesta)
            return respuesta
        if titulo:
            foco = await self._foco(programa, parametros.get('tipo', 'cualquiera'))
            await self.chat.registrar_apertura(origen, foco=foco)
        return await self.chat.responder(mensaje)

    async def _foco(self, programa: str, tipo: str) -> Foco | None:
        if not programa or self.resolver_programa is None:
            return None
        try:
            resolucion = await self.resolver_programa.ejecutar(programa, a_tipo(tipo), aproximar=False)
        except FuenteNoDisponible:
            return None
        if resolucion.estado == 'unico':
            elegido = resolucion.programas[0]
            return Foco(elegido.categoria, elegido.id, elegido.nombre, elegido.url)
        return None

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
