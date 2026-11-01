"""Proceso «pedir precios»: recopila los datos del formulario web de «Más información».

Los campos y sus límites son los del formulario del plugin (`flacso-consultas.php`).
El dominio solo valida y lleva la cuenta de lo que falta; no habla con ningún sistema.
"""

import re
import unicodedata
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Literal

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from asistente.domain.programas import Categoria, Foco

# Mismas opciones que el formulario web (el valor «Otro» se reemplaza por el país real).
PAISES = (
    "Uruguay", "Argentina", "Bolivia", "Brasil", "Chile", "Colombia", "Costa Rica", "Cuba",
    "Ecuador", "El Salvador", "Guatemala", "Haití", "Honduras", "México", "Nicaragua",
    "Panamá", "Paraguay", "Perú", "República Dominicana", "Venezuela",
)
NIVELES = (
    "Título universitario",
    "Título terciario no universitario",
    "Estudiante en curso (aún no egresado/a)",
    "Sin formación terciaria",
)

ETIQUETAS = {
    "nombre": "nombre",
    "apellido": "apellido",
    "correo": "correo electrónico",
    "pais": "país de residencia",
    "profesion": "profesión",
    "nivel_academico": "nivel académico",
}
CAMPOS = tuple(ETIQUETAS)

_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s.]+$")


def carta_con_utm(url_programa: str, canal: str) -> str:
    """Enlace a la carta de una oferta (`<url>/carta`, como en el plugin) con su atribución.

    Convención UTM del asistente: fuente = canal, medio = dm, campaña = asistente_ia.
    Conserva los parámetros que la URL ya traiga.
    """
    partes = urlsplit(url_programa)
    consulta = dict(parse_qsl(partes.query))
    consulta |= {
        "utm_source": canal,
        "utm_medium": "dm",
        "utm_campaign": "asistente_ia",
        "utm_content": "carta",
    }
    ruta = partes.path.rstrip("/") + "/carta"
    return urlunsplit((partes.scheme, partes.netloc, ruta, urlencode(consulta), ""))


def enlace_de_carta(programa: Foco, canal: str) -> str:
    """Solo las ofertas con inscripción abierta tienen carta para mostrar; si no, vacío."""
    if programa.categoria is Categoria.OFERTA and programa.inscripcion_abierta and programa.url:
        return carta_con_utm(programa.url, canal)
    return ""


class EtapaPrecios(StrEnum):
    ELIGIENDO_PROGRAMA = "eligiendo_programa"
    RECOPILANDO = "recopilando"
    CONFIRMANDO = "confirmando"


@dataclass(frozen=True)
class DatosContacto:
    nombre: str = ""
    apellido: str = ""
    correo: str = ""
    pais: str = ""
    profesion: str = ""
    nivel_academico: str = ""

    def faltantes(self) -> list[str]:
        return [campo for campo in CAMPOS if not getattr(self, campo)]


@dataclass(frozen=True)
class ProcesoPrecios:
    etapa: EtapaPrecios
    datos: DatosContacto
    programa: Foco | None = None


@dataclass(frozen=True)
class ConsultaPrecios:
    """Lo que se registra en el sitio al confirmar."""

    event_id: str
    canal: str
    programa: Foco
    datos: DatosContacto
    mensaje: str


@dataclass(frozen=True)
class ResultadoRegistro:
    estado: Literal["registrada", "duplicada", "simulada", "rechazada", "no_disponible"]


def _sin_acentos(texto: str) -> str:
    base = unicodedata.normalize("NFD", texto)
    return "".join(c for c in base if unicodedata.category(c) != "Mn").casefold()


def _texto(valor: str, minimo: int, maximo: int) -> str | None:
    limpio = " ".join(valor.split())
    return limpio if minimo <= len(limpio) <= maximo else None


def _correo(valor: str) -> str | None:
    limpio = valor.strip().lower()
    return limpio if len(limpio) <= 100 and _CORREO.match(limpio) else None


def _pais(valor: str) -> str | None:
    limpio = _texto(valor, 2, 100)
    if limpio is None:
        return None
    for conocido in PAISES:
        if _sin_acentos(conocido) == _sin_acentos(limpio):
            return conocido
    return limpio


def _nivel(valor: str) -> str | None:
    for conocido in NIVELES:
        if _sin_acentos(conocido) == _sin_acentos(valor.strip()):
            return conocido
    return None


_VALIDADORES = {
    "nombre": lambda v: _texto(v, 2, 50),
    "apellido": lambda v: _texto(v, 2, 50),
    "correo": _correo,
    "pais": _pais,
    "profesion": lambda v: _texto(v, 2, 100),
    "nivel_academico": _nivel,
}


def aplicar(datos: DatosContacto, nuevos: dict[str, str]) -> tuple[DatosContacto, list[str]]:
    """Incorpora los valores informados. Devuelve los datos y los campos que vinieron
    pero no son válidos (se vuelven a pedir)."""
    validos: dict[str, str] = {}
    rechazados: list[str] = []
    for campo, valor in nuevos.items():
        if campo not in _VALIDADORES or not valor or not valor.strip():
            continue
        normalizado = _VALIDADORES[campo](valor)
        if normalizado is None:
            rechazados.append(campo)
        else:
            validos[campo] = normalizado
    return replace(datos, **validos), rechazados
