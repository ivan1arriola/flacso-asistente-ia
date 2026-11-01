"""Vocabulario neutral entre el agente y cualquier proveedor de IA.

Son dataclasses sin dependencias externas: el historial guardado en una sesión
no queda atado al SDK de ningún proveedor.
"""

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class ToolSpec:
    """Descripción de una herramienta; `parameters` es un JSON Schema."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]
    id: str | None = None
    # Datos opacos y serializables a JSON que solo el cliente del proveedor
    # interpreta (p. ej. firmas de razonamiento que debe devolver intactas).
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolResult:
    name: str
    data: dict[str, Any]
    call_id: str | None = None


@dataclass(frozen=True)
class Message:
    """Un turno: `user` (texto), `assistant` (texto y/o llamadas) o `tool` (resultados)."""

    role: Literal["user", "assistant", "tool"]
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_results: tuple[ToolResult, ...] = ()


@dataclass(frozen=True)
class LLMReply:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()


class ProveedorNoDisponible(Exception):
    """Fallo transitorio del proveedor (sin cuota, sobrecarga, timeout).

    Cada cliente traduce sus errores de este tipo; el resto (pedido inválido, clave
    incorrecta) se propaga tal cual porque un respaldo no lo arregla.
    """
