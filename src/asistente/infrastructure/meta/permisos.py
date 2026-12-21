"""Qué permisos necesita el token de cada canal y qué le falta. Sin red: el cliente trae los datos de Meta.

Facebook rechaza con 403 lo que el token no puede hacer (por ejemplo, ocultar un comentario sin
`pages_manage_engagement`). Evaluar los permisos avisa antes de que lleguen los rechazos.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

# Permiso → para qué lo usa el asistente.
REQUERIDOS = {
    "messenger": {
        "pages_messaging": "responder mensajes privados",
        "pages_read_engagement": "leer los comentarios",
        "pages_manage_engagement": "responder, ocultar y eliminar comentarios",
        "pages_manage_metadata": "recibir los avisos de Meta (webhook)",
        "pages_show_list": "acceder a la Página",
    },
}
AVISO_VENCIMIENTO = timedelta(days=7)


@dataclass(frozen=True)
class Permisos:
    """Lo que Meta dice del token. `codigo` no vacío: no se pudo consultar."""

    valido: bool = False
    concedidos: frozenset[str] = frozenset()
    vence: datetime | None = None  # None: no vence
    codigo: str = ""


def faltantes(canal: str, permisos: Permisos) -> dict[str, str]:
    return {p: uso for p, uso in REQUERIDOS.get(canal, {}).items() if p not in permisos.concedidos}


def de_debug_token(datos: dict) -> Permisos:
    """Interpreta la respuesta de `GET /debug_token`."""
    d = datos.get("data") if isinstance(datos.get("data"), dict) else {}
    scopes = d.get("scopes") if isinstance(d.get("scopes"), list) else []
    vence = d.get("expires_at")
    return Permisos(
        valido=d.get("is_valid") is True,
        concedidos=frozenset(s for s in scopes if isinstance(s, str)),
        vence=datetime.fromtimestamp(vence, UTC) if isinstance(vence, int) and vence > 0 else None,
    )


def resumen(canal: str, nombre: str, permisos: Permisos | None, ahora: datetime) -> str:
    """Una línea para /estado. Nunca incluye el token."""
    if permisos is None or canal not in REQUERIDOS:
        return f"⚪ {nombre}: permisos sin verificar (Meta no permite consultarlos para este canal)"
    if permisos.codigo:
        return f"⚪ {nombre}: no se pudieron consultar los permisos ({permisos.codigo})"
    if not permisos.valido:
        return f"❌ {nombre}: el token no es válido. Generá uno nuevo y cargalo en el panel."
    lineas = []
    if falta := faltantes(canal, permisos):
        detalle = "; ".join(f"{p} ({uso})" for p, uso in falta.items())
        lineas.append(f"❌ {nombre}: al token le faltan permisos: {detalle}")
    else:
        lineas.append(f"✅ {nombre}: el token tiene todos los permisos")
    if permisos.vence is not None and permisos.vence - ahora <= AVISO_VENCIMIENTO:
        lineas.append(f"⚠️ {nombre}: el token vence el {permisos.vence:%d/%m}. Usá un token que no venza.")
    return "\n".join(lineas)
