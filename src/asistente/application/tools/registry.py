import logging
from typing import Any

from pydantic import ValidationError

from asistente.application.llm import ToolSpec
from asistente.application.tools.base import Resultado, Tool
from asistente.domain.ports import FuenteNoDisponible

log = logging.getLogger(__name__)


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        self._tools = {tool.name: tool for tool in tools}

    def specs(self, permitidas: frozenset[str] | None = None) -> list[ToolSpec]:
        """Todas las herramientas, o solo las `permitidas` (las que habilita la intención)."""
        return [
            tool.spec()
            for nombre, tool in self._tools.items()
            if permitidas is None or nombre in permitidas
        ]

    async def execute(
        self, name: str, raw_args: dict[str, Any], permitidas: frozenset[str] | None = None
    ) -> Resultado:
        """Nunca lanza: un error se devuelve al modelo para que lo explique."""
        tool = self._tools.get(name)
        if tool is None or (permitidas is not None and name not in permitidas):
            return Resultado({"error": f"Herramienta desconocida: {name}"})
        try:
            args = tool.Input.model_validate(raw_args)
        except ValidationError:
            return Resultado({"error": "Argumentos inválidos."})
        try:
            return await tool.run(args)
        except FuenteNoDisponible:
            return Resultado({"error": "El sitio no respondió en este momento."})
        except Exception:
            log.exception("Falló la herramienta %s", name)
            return Resultado({"error": "No se pudo completar la consulta."})
