"""Sesion <-> dict JSON. Versionado para poder migrar el formato guardado.

v2 agrega `estado.precios` (proceso «pedir precios»); `desde_dict` sigue leyendo v1.
"""

from dataclasses import asdict
from typing import Any

from asistente.application.llm import Message, ToolCall, ToolResult
from asistente.application.ports import Sesion
from asistente.domain.consulta_precios import DatosContacto, EtapaPrecios, ProcesoPrecios
from asistente.domain.conversacion import EstadoConversacion, Etapa
from asistente.domain.programas import Categoria, Foco

VERSION = 2


def _foco_a_dict(foco: Foco | None) -> dict[str, Any] | None:
    if foco is None:
        return None
    return {
        "categoria": foco.categoria.value,
        "id": foco.id,
        "nombre": foco.nombre,
        "url": foco.url,
        "inscripcion_abierta": foco.inscripcion_abierta,
    }


def _foco_desde_dict(data: dict[str, Any] | None) -> Foco | None:
    if not data:
        return None
    return Foco(
        Categoria(data["categoria"]),
        data["id"],
        data["nombre"],
        data.get("url", ""),  # formatos anteriores no los guardaban
        data.get("inscripcion_abierta", False),
    )


def a_dict(sesion: Sesion) -> dict[str, Any]:
    precios = sesion.estado.precios
    return {
        "v": VERSION,
        "estado": {
            "etapa": sesion.estado.etapa.value,
            "foco": _foco_a_dict(sesion.estado.foco),
            "precios": (
                {
                    "etapa": precios.etapa.value,
                    "datos": asdict(precios.datos),
                    "programa": _foco_a_dict(precios.programa),
                }
                if precios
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
    precios = data["estado"].get("precios")
    estado = EstadoConversacion(
        etapa=Etapa(data["estado"]["etapa"]),
        foco=_foco_desde_dict(data["estado"]["foco"]),
        precios=(
            ProcesoPrecios(
                EtapaPrecios(precios["etapa"]),
                DatosContacto(**precios["datos"]),
                _foco_desde_dict(precios["programa"]),
            )
            if precios
            else None
        ),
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
