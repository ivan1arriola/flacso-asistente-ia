"""Las variables que `asistente-config` puede cambiar, y cómo se validan.

La lista es CERRADA: cualquier otra (Meta, la base, el token de consultas) se cambia a mano. Los
valores se validan con un formato estricto (solo caracteres seguros), así que ninguno puede traer
saltos de línea ni comillas que se cuelen como otra variable en el `.env`. Los mensajes de error
nombran la variable pero nunca repiten el valor.
"""

import re
from dataclasses import dataclass

from pydantic import ValidationError

from asistente.config import Settings


class ErrorConfiguracion(ValueError):
    """Un cambio no válido. El mensaje es seguro de mostrar: no incluye valores."""


NIVELES_RAZONAMIENTO = ("minimal", "low", "medium", "high")

_CLAVE = re.compile(r"[A-Za-z0-9_-]{20,200}")
_MODELO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


@dataclass(frozen=True)
class Variable:
    nombre: str  # el nombre en el `.env`
    secreta: bool
    puede_estar_vacia: bool
    descripcion: str

    def validar(self, valor: str) -> str:
        if valor == "":
            if self.puede_estar_vacia:
                return ""
            raise ErrorConfiguracion(f"{self.nombre}: no puede estar vacía.")
        if self.nombre == "GEMINI_API_KEY":
            ok = _CLAVE.fullmatch(valor)
            ayuda = "de 20 a 200 caracteres: letras, números, guion y guion bajo"
        elif self.nombre == "GEMINI_THINKING_LEVEL":
            ok = valor in NIVELES_RAZONAMIENTO
            ayuda = "una de: " + ", ".join(NIVELES_RAZONAMIENTO)
        else:
            ok = _MODELO.fullmatch(valor)
            ayuda = "letras, números, punto, guion y guion bajo (hasta 100 caracteres)"
        if not ok:
            raise ErrorConfiguracion(f"{self.nombre}: formato inválido ({ayuda}).")
        return valor


VARIABLES: dict[str, Variable] = {
    v.nombre: v
    for v in (
        Variable("GEMINI_API_KEY", True, False, "clave de Gemini"),
        Variable("GEMINI_MODEL", False, False, "modelo principal"),
        Variable("GEMINI_FALLBACK_MODEL", False, True, "modelo de respaldo (vacío = sin respaldo)"),
        Variable("GEMINI_THINKING_LEVEL", False, False, "nivel de razonamiento"),
    )
}


def validar_cambios(cambios: dict[str, str]) -> dict[str, str]:
    """Valida los cambios pedidos. Rechaza cualquier variable fuera de la lista cerrada."""
    desconocidas = sorted(set(cambios) - set(VARIABLES))
    if desconocidas:
        raise ErrorConfiguracion(
            "Variable no permitida: " + ", ".join(desconocidas) + ". Solo se pueden cambiar: "
            + ", ".join(VARIABLES) + "."
        )
    return {nombre: VARIABLES[nombre].validar(valor) for nombre, valor in cambios.items()}


def validar_con_settings(valores: dict[str, str]) -> Settings:
    """Comprueba el conjunto final con el mismo `Settings` que usa el servicio."""
    try:
        return Settings(_env_file=None, **{k.lower(): v for k, v in valores.items() if k in VARIABLES})
    except ValidationError as error:
        campos = sorted({str(e["loc"][0]).upper() for e in error.errors() if e["loc"]})
        raise ErrorConfiguracion("La configuración resultante no es válida: " + ", ".join(campos) + ".") from None


def enmascarar(valor: str, secreta: bool) -> str:
    """Lo que se muestra de un valor: una clave solo deja ver sus últimos 4 caracteres."""
    if valor == "":
        return "(vacío)"
    if not secreta:
        return valor
    return "…" + valor[-4:] if len(valor) >= 12 else "…"
