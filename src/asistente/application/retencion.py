"""Política de expiración por inactividad y retención de sesiones.

Los plazos predeterminados son propuestas configurables: el borrado automático en base de datos
no se activa por defecto hasta que los valores definitivos sean aprobados por la institución.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from asistente.application.ports import Sesion, SessionStore
from asistente.domain.consulta_informacion import EtapaInformacion
from asistente.domain.conversacion import EstadoConversacion, Etapa

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PoliticaRetencion:
    """Plazos propuestos para expiración en lectura y purga de almacenamiento."""

    # Opciones rápidas/listas del último mensaje.
    ttl_opciones: timedelta = timedelta(hours=1)
    # Etapa de confirmación («Sí, enviar»): pasado este tiempo exige revisar de nuevo el resumen.
    ttl_confirmacion: timedelta = timedelta(hours=2)
    # Datos personales temporales de un pedido no confirmado.
    ttl_pedido_pendiente: timedelta = timedelta(hours=24)
    # Contexto conversacional general (historial y foco).
    ttl_inactividad_sesion: timedelta = timedelta(days=180)
    # Ventana para conciliar o reintentar un pedido cuyo registro remoto quedó incierto (timeout/5xx).
    ttl_conciliacion_incierto: timedelta = timedelta(days=30)
    # Plazo propuesto para eliminar sesiones inactivas del almacén cuando se ejecuta la purga.
    ttl_retencion_bd: timedelta = timedelta(days=30)
    expiracion_habilitada: bool = False


def a_utc(valor: datetime | str | None) -> datetime | None:
    """Normaliza una marca de tiempo a UTC con zona horaria explícita."""
    if valor is None:
        return None
    if isinstance(valor, str):
        try:
            valor = datetime.fromisoformat(valor)
        except ValueError:
            return None
    if valor.tzinfo is None:
        return valor.replace(tzinfo=UTC)
    return valor.astimezone(UTC)


def aplicar_expiracion(
    sesion: Sesion,
    updated_at: datetime | str | None,
    ahora: datetime,
    politica: PoliticaRetencion,
) -> Sesion:
    """Aplica la caducidad por inactividad al cargar una sesión, sin borrar la fila."""
    if not politica.expiracion_habilitada:
        return sesion
    instante = a_utc(updated_at)
    ahora_utc = a_utc(ahora) or datetime.now(UTC)
    if instante is None:
        return sesion
    inactividad = ahora_utc - instante
    if inactividad <= timedelta(0):
        return sesion

    opciones = () if inactividad >= politica.ttl_opciones else sesion.opciones
    info = sesion.estado.informacion
    pedido_expirado = sesion.estado.pedido_expirado

    if info is not None:
        if info.registro_incierto:
            if inactividad >= politica.ttl_conciliacion_incierto:
                info = None
                pedido_expirado = True
                opciones = ()
            elif inactividad >= politica.ttl_confirmacion:
                # Preserva id_proceso, programa y datos para conciliar/reintentar sin duplicar,
                # pero exige volver a revisar el resumen antes de enviar.
                info = replace(
                    info,
                    etapa=EtapaInformacion.RECOPILANDO,
                    confirmacion_expirada=True,
                    id_resumen="",
                )
                opciones = ()
        else:
            if inactividad >= politica.ttl_pedido_pendiente:
                info = None
                pedido_expirado = True
                opciones = ()
            elif (
                inactividad >= politica.ttl_confirmacion
                and info.etapa is EtapaInformacion.CONFIRMANDO
            ):
                info = replace(
                    info,
                    etapa=EtapaInformacion.RECOPILANDO,
                    confirmacion_expirada=True,
                    id_resumen="",
                )
                opciones = ()

    if inactividad >= politica.ttl_inactividad_sesion:
        if info is not None:
            # Solo ocurre cuando hay un pedido con resultado remoto incierto aún conciliable.
            estado = EstadoConversacion(
                etapa=Etapa.EN_PROGRAMA if info.programa else Etapa.INICIO,
                foco=info.programa,
                informacion=info,
                pedido_expirado=pedido_expirado,
            )
            return Sesion(history=[], estado=estado, opciones=())
        estado = EstadoConversacion(
            etapa=Etapa.INICIO,
            foco=None,
            informacion=None,
            pedido_expirado=pedido_expirado,
        )
        return Sesion(history=[], estado=estado, opciones=())

    estado = replace(sesion.estado, informacion=info, pedido_expirado=pedido_expirado)
    return Sesion(history=list(sesion.history), estado=estado, opciones=opciones)


def tiene_registro_incierto_vigente(
    datos_o_sesion: dict[str, Any] | Sesion,
    updated_at: datetime | str | None,
    limite_incierto: datetime,
) -> bool:
    """True si la sesión tiene un pedido con resultado remoto incierto dentro del plazo de conciliación."""
    instante = a_utc(updated_at)
    limite = a_utc(limite_incierto)
    if instante is None or limite is None or instante < limite:
        return False
    if isinstance(datos_o_sesion, Sesion):
        info = datos_o_sesion.estado.informacion
        return bool(info is not None and info.registro_incierto)
    estado = datos_o_sesion.get("estado") if isinstance(datos_o_sesion, dict) else None
    info_dict = estado.get("informacion") if isinstance(estado, dict) else None
    return bool(isinstance(info_dict, dict) and info_dict.get("registro_incierto") is True)


@dataclass(frozen=True)
class ResultadoPurga:
    eliminadas: int
    corte_inactividad: datetime
    corte_inciertos: datetime


class PurgarSesionesVencidas:
    """Ejecuta una pasada de limpieza de sesiones vencidas y emite métricas sin datos personales."""

    def __init__(
        self,
        store: SessionStore,
        politica: PoliticaRetencion | None = None,
        ahora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._store = store
        self._politica = politica or PoliticaRetencion()
        self._ahora = ahora

    async def ejecutar(self) -> ResultadoPurga:
        ahora = a_utc(self._ahora()) or datetime.now(UTC)
        corte = ahora - self._politica.ttl_retencion_bd
        plazo_incierto = max(
            self._politica.ttl_retencion_bd, self._politica.ttl_conciliacion_incierto
        )
        corte_inciertos = ahora - plazo_incierto
        purgar = getattr(self._store, "purge_older_than", None)
        if purgar is None:
            return ResultadoPurga(0, corte, corte_inciertos)
        eliminadas = await purgar(corte, preservar_inciertos_hasta=corte_inciertos)
        log.info(
            "Purga de sesiones ejecutada: eliminadas=%d corte=%s corte_inciertos=%s",
            eliminadas,
            corte.isoformat(),
            corte_inciertos.isoformat(),
        )
        return ResultadoPurga(
            eliminadas=eliminadas,
            corte_inactividad=corte,
            corte_inciertos=corte_inciertos,
        )


class TareaPurgaPeriodica:
    """Tarea opcional en segundo plano para purga periódica (desactivada por defecto)."""

    def __init__(
        self,
        purgador: PurgarSesionesVencidas,
        intervalo_segundos: float = 3600.0,
    ) -> None:
        self._purgador = purgador
        self._intervalo = max(1.0, intervalo_segundos)
        self._tarea: asyncio.Task[None] | None = None

    def iniciar(self) -> None:
        if self._tarea is None or self._tarea.done():
            self._tarea = asyncio.create_task(self._bucle())

    async def _bucle(self) -> None:
        while True:
            await asyncio.sleep(self._intervalo)
            try:
                await self._purgador.ejecutar()
            except Exception as exc:
                log.warning("Fallo en tarea de purga (%s)", type(exc).__name__)

    async def close(self) -> None:
        if self._tarea is not None and not self._tarea.done():
            self._tarea.cancel()
            try:
                await self._tarea
            except asyncio.CancelledError:
                pass
        self._tarea = None

