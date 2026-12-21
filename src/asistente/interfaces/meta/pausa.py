"""Freno de emergencia por Telegram: /pausa y /reanudar, cada uno con un botón de confirmación.

El cambio se guarda por la misma vía que el panel (`ConfiguracionViva`), así queda en el historial de cambios.
"""

import logging
import re
import time

log = logging.getLogger(__name__)

PREFIJO = "z"
_DATO = re.compile(rf"{PREFIJO}:([prx])(?::([0-9]{{1,12}}))?")
VIGENCIA_SEGUNDOS = 15 * 60  # una confirmación olvidada en el chat no puede reanudar días después
TEXTO_VENCIDO = "Esa confirmación venció. Mandá /pausa o /reanudar de nuevo."

TEXTO_SIN_CONFIG = "La pausa no se puede cambiar desde acá. Hacelo desde el panel, en Configuración."


class Pausa:
    def __init__(self, telegram, leer, fijar=None, reloj=time.time) -> None:
        self._telegram = telegram
        self._reloj = reloj
        self._leer = leer  # () -> bool: si hoy está en pausa
        self.fijar = fijar  # async (pausada, quien) -> motivo de rechazo o None; lo conecta ConfiguracionViva

    async def pedir(self, pausar: bool) -> None:
        if self._leer() == pausar:
            await self._telegram.enviar("Ya está en pausa." if pausar else "Ya está respondiendo.")
            return
        if pausar:
            texto = ("¿Pausar todas las respuestas?\n\nEl asistente deja de contestar en todos los canales. "
                     "Los mensajes que lleguen mientras tanto no se contestan después.")
            boton = ("⏸ Sí, pausar", f"{PREFIJO}:p:{int(self._reloj())}")
        else:
            texto = ("¿Reanudar las respuestas?\n\nVuelve a contestar los mensajes nuevos. "
                     "Lo que llegó durante la pausa queda sin contestar.")
            boton = ("▶️ Sí, reanudar", f"{PREFIJO}:r:{int(self._reloj())}")
        await self._telegram.enviar_con_botones(texto, [[boton, ("Cancelar", f"{PREFIJO}:x")]])

    async def pulsar(self, dato: str, mensaje_id: int | None, usuario_id: str) -> str | None:
        """Atiende un botón. Devuelve qué mostrar, o None si el dato no es de la pausa."""
        partes = _DATO.fullmatch(dato)
        if partes is None:
            return None
        accion = partes[1]
        if accion == "x":
            return await self._cerrar(mensaje_id, "Cancelado. No se cambió nada.", "Cancelado.")
        if partes[2] is None or self._reloj() - int(partes[2]) > VIGENCIA_SEGUNDOS:
            return await self._cerrar(mensaje_id, TEXTO_VENCIDO, "Venció.")
        pausar = accion == "p"
        if self._leer() == pausar:  # segundo toque, o ya lo cambió otra persona
            return await self._cerrar(mensaje_id, "Ya estaba así. No se cambió nada.", "Ya estaba así.")
        if self.fijar is None:
            return TEXTO_SIN_CONFIG
        quien = f"telegram:{usuario_id}"
        if motivo := await self.fijar(pausar, quien):
            return motivo[:190]
        log.warning("Respuestas %s desde Telegram", "pausadas" if pausar else "reanudadas")
        return await self._cerrar(
            mensaje_id,
            f"⏸ Respuestas en pausa, por {quien}. Para volver, /reanudar." if pausar
            else f"▶️ Respuestas reanudadas, por {quien}.",
            "En pausa." if pausar else "Reanudado.",
        )

    async def _cerrar(self, mensaje_id: int | None, texto: str, respuesta: str) -> str:
        if mensaje_id is not None:
            ok, motivo = await self._telegram.editar(mensaje_id, texto, None)
            if not ok:
                log.warning("No se pudo actualizar el aviso de pausa (%s)", motivo)
        return respuesta
