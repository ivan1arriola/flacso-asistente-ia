"""Sesion <-> dict JSON. Versionado para poder migrar el formato guardado.

v2 agrega `estado.informacion` (proceso «pedir más información»); `desde_dict` sigue leyendo v1.
"""

from dataclasses import asdict
from typing import Any

from asistente.application.llm import Message, ToolCall, ToolResult
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
from asistente.domain.consulta_informacion import (
    DatosContacto,
    EtapaInformacion,
    NivelAcademico,
    ProcesoInformacion,
)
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


def _datos_a_dict(datos: DatosContacto) -> dict[str, Any]:
    d = asdict(datos)
    d["nivel_academico"] = datos.nivel_academico.value if datos.nivel_academico else ""
    return d


def _datos_desde_dict(d: dict[str, Any]) -> DatosContacto:
    nivel = d.get("nivel_academico") or None
    return DatosContacto(**{**d, "nivel_academico": NivelAcademico(nivel) if nivel else None})


def a_dict(sesion: Sesion) -> dict[str, Any]:
    informacion = sesion.estado.informacion
    return {
        "v": VERSION,
        "opciones": [
            {"titulo": o.titulo, "valor": o.valor, "url": o.url, "detalle": o.detalle, "corto": o.corto}
            for o in sesion.opciones
        ],
        "acciones_opciones": {
            str(i): {"plantilla": o.plantilla, "parametros": o.parametros}
            for i, o in enumerate(sesion.opciones) if o.plantilla or o.parametros
        },
        "estado": {
            "etapa": sesion.estado.etapa.value,
            "foco": _foco_a_dict(sesion.estado.foco),
            "pedido_expirado": sesion.estado.pedido_expirado,
            "registro_reciente": sesion.estado.registro_reciente,
            "registro_simulado": sesion.estado.registro_simulado,
            "informacion": (
                {
                    "etapa": informacion.etapa.value,
                    "datos": _datos_a_dict(informacion.datos),
                    "programa": _foco_a_dict(informacion.programa),
                    "consulta": informacion.consulta,
                    "id_proceso": informacion.id_proceso,
                    "registro_incierto": informacion.registro_incierto,
                    "confirmacion_expirada": informacion.confirmacion_expirada,
                    "id_resumen": informacion.id_resumen,
                }
                if informacion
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
    informacion = data["estado"].get("informacion") or data["estado"].get("precios")  # clave anterior
    estado = EstadoConversacion(
        etapa=Etapa(data["estado"]["etapa"]),
        foco=_foco_desde_dict(data["estado"]["foco"]),
        pedido_expirado=bool(data["estado"].get("pedido_expirado", False)),
        registro_reciente=str(data["estado"].get("registro_reciente", "")),
        registro_simulado=bool(data["estado"].get("registro_simulado", False)),
        informacion=(
            ProcesoInformacion(
                EtapaInformacion(informacion["etapa"]),
                _datos_desde_dict(informacion["datos"]),
                _foco_desde_dict(informacion["programa"]),
                informacion.get("consulta", ""),
                registro_incierto=bool(informacion.get("registro_incierto", False)),
                confirmacion_expirada=bool(informacion.get("confirmacion_expirada", False)),
                id_resumen=informacion.get("id_resumen") or "",
                **({"id_proceso": informacion["id_proceso"]} if informacion.get("id_proceso") else {}),
            )
            if informacion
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
    acciones = data.get("acciones_opciones", {})
    opciones = tuple(
        Opcion(**(o | acciones.get(str(i), {}))) for i, o in enumerate(data.get("opciones", []))
    )
    return Sesion(history=history, estado=estado, opciones=opciones)
