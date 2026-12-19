"""Avisa por Telegram cuando Meta rechaza las respuestas por el token o sus permisos: no se arregla solo."""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from asistente.infrastructure.meta.errores import PERMISO, TOKEN, explicar, tipo_de
from asistente.infrastructure.meta.models import ResultadoEnvio

log = logging.getLogger(__name__)

NOMBRE_RED = {"instagram": "Instagram", "messenger": "Facebook"}
RECORDATORIO = timedelta(hours=24)


class VigiaRechazos:
    """Un aviso por red, que se repite a las 24 h si sigue fallando. Nunca lanza: no puede frenar las respuestas."""

    def __init__(self, avisar: Callable[[str], Awaitable[tuple[bool, str]]] | None = None,
                 ahora: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.avisar, self._ahora = avisar, ahora
        self._avisado: dict[str, datetime] = {}

    async def registrar(self, canal: str, que: str, resultado: ResultadoEnvio) -> None:
        if resultado.estado == "enviada":
            return
        log.warning("Meta no aceptó %s en %s: %s (%s)", que, canal, resultado.estado, resultado.codigo or "sin código")
        if tipo_de(resultado.codigo) not in (TOKEN, PERMISO) or self.avisar is None:
            return
        ahora, ultimo = self._ahora(), self._avisado.get(canal)
        if ultimo is not None and ahora - ultimo < RECORDATORIO:
            return
        red = NOMBRE_RED.get(canal, canal)
        try:
            enviado, motivo = await self.avisar(
                f"⚠️ {red} rechazó {que} del asistente ({resultado.codigo}).\n{explicar(resultado.codigo)}\n"
                f"Mientras no se corrija, puede haber personas sin respuesta. Se carga en el panel: Configuración, {red}.")
            if enviado:
                self._avisado[canal] = ahora
            else:
                log.warning("No se pudo avisar el rechazo de Meta (%s)", motivo)
        except Exception as exc:
            log.warning("No se pudo avisar el rechazo de Meta (%s)", type(exc).__name__)
