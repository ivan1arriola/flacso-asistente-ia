"""Sesion <-> dict JSON. Versionado para poder migrar el formato guardado."""

from typing import Any

from asistente.application.llm import Message, ToolCall, ToolResult
from asistente.application.ports import Sesion
from asistente.domain.conversacion import EstadoConversacion, Etapa, Foco
from asistente.domain.programas import Categoria

VERSION = 1


def a_dict(sesion: Sesion) -> dict[str, Any]:
    foco = sesion.estado.foco
    return {
        "v": VERSION,
        "estado": {
            "etapa": sesion.estado.etapa.value,
            "foco": (
                {"categoria": foco.categoria.value, "id": foco.id, "nombre": foco.nombre}
                if foco
                else None
            ),
        },
        "history": [
            {
                "role": m.role,
                "text": m.text,
                "tool_calls": [
                    {"name": c.name, "args": c.args, "id": c.id, "extra": c.extra}
                    for c in m.tool_calls
                ],
                "tool_results": [
                    {"name": r.name, "data": r.data, "call_id": r.call_id}
                    for r in m.tool_results
                ],
            }
            for m in sesion.history
        ],
    }


def desde_dict(data: dict[str, Any]) -> Sesion:
    foco = data["estado"]["foco"]
    estado = EstadoConversacion(
        etapa=Etapa(data["estado"]["etapa"]),
        foco=Foco(Categoria(foco["categoria"]), foco["id"], foco["nombre"]) if foco else None,
    )
    history = [
        Message(
            role=m["role"],
            text=m["text"],
            tool_calls=tuple(
                ToolCall(c["name"], c["args"], c["id"], c["extra"]) for c in m["tool_calls"]
            ),
            tool_results=tuple(
                ToolResult(r["name"], r["data"], r["call_id"]) for r in m["tool_results"]
            ),
        )
        for m in data["history"]
    ]
    return Sesion(history=history, estado=estado)
