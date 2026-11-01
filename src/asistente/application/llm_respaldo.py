import logging
import time
from collections.abc import Callable

from asistente.application.llm import LLMReply, Message, ProveedorNoDisponible, ToolSpec
from asistente.application.ports import LLMClient

log = logging.getLogger(__name__)


class LLMConRespaldo:
    """Usa el cliente principal y, si no está disponible, el de respaldo.

    Solo conmuta ante `ProveedorNoDisponible` (cuota, sobrecarga, timeout). Tras una
    falla el principal descansa `enfriamiento` segundos: con la cuota diaria agotada,
    reintentarlo en cada llamada sumaría demora a cada mensaje.
    """

    def __init__(
        self,
        principal: LLMClient,
        respaldo: LLMClient,
        enfriamiento: float = 60.0,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self._principal = principal
        self._respaldo = respaldo
        self._enfriamiento = enfriamiento
        self._reloj = reloj
        self._descansa_hasta = 0.0

    async def generate(
        self,
        history: list[Message],
        system_prompt: str,
        tools: list[ToolSpec],
        forzar_herramienta: str | None = None,
        obligar_herramienta: bool = False,
    ) -> LLMReply:
        if self._reloj() >= self._descansa_hasta:
            try:
                return await self._principal.generate(
                    history, system_prompt, tools, forzar_herramienta, obligar_herramienta
                )
            except ProveedorNoDisponible as error:
                self._descansa_hasta = self._reloj() + self._enfriamiento
                log.warning("Proveedor principal no disponible (%s); uso el respaldo", error)
        return await self._respaldo.generate(
            history, system_prompt, tools, forzar_herramienta, obligar_herramienta
        )
