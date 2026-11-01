"""Proceso «pedir más información»: recopila los datos del formulario web de «Más información».

Los campos y sus límites son los del formulario del plugin (`flacso-consultas.php`).
El dominio solo valida y lleva la cuenta de lo que falta; no habla con ningún sistema.
"""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any, Literal

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from asistente.domain.programas import Categoria, Foco

# Mismas opciones que el formulario web (el valor «Otro» se reemplaza por el país real).
PAISES = (
    "Uruguay", "Argentina", "Bolivia", "Brasil", "Chile", "Colombia", "Costa Rica", "Cuba",
    "Ecuador", "El Salvador", "Guatemala", "Haití", "Honduras", "México", "Nicaragua",
    "Panamá", "Paraguay", "Perú", "República Dominicana", "Venezuela",
)


class NivelAcademico(StrEnum):
    """Mismas opciones (y mismo texto) que el campo «Nivel académico» del formulario web."""

    UNIVERSITARIO = "Título universitario"
    TERCIARIO = "Título terciario no universitario"
    EN_CURSO = "Estudiante en curso (aún no egresado/a)"
    SIN_FORMACION_TERCIARIA = "Sin formación terciaria"


NIVELES = tuple(n.value for n in NivelAcademico)

# La profesión no es obligatoria: si la persona no la informa, se anota esto.
NO_RESPONDE = "No responde"

ETIQUETAS = {
    "nombre": "nombre",
    "apellido": "apellido",
    "correo": "correo electrónico",
    "pais": "país de residencia",
    "profesion": "profesión",
    "nivel_academico": "nivel académico",
}
CAMPOS = tuple(ETIQUETAS)
OPCIONALES = frozenset({"profesion"})
REQUERIDOS = tuple(c for c in CAMPOS if c not in OPCIONALES)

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


class EtapaInformacion(StrEnum):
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
    nivel_academico: NivelAcademico | None = None

    def faltantes(self) -> list[str]:
        """Los datos obligatorios que todavía no están (la profesión no cuenta)."""
        return [campo for campo in REQUERIDOS if not getattr(self, campo)]

    def sin_pedir(self) -> list[str]:
        """Lo que hay que pedir: lo obligatorio que falta y la profesión si aún no se dio."""
        return [
            c for c in CAMPOS
            if (c in OPCIONALES and not getattr(self, c)) or c in self.faltantes()
        ]

    def con_profesion_por_defecto(self) -> "DatosContacto":
        """Quien no informa su profesión queda como «No responde»."""
        return self if self.profesion else replace(self, profesion=NO_RESPONDE)


@dataclass(frozen=True)
class ProcesoInformacion:
    etapa: EtapaInformacion
    datos: DatosContacto
    programa: Foco | None = None
    consulta: str = ""  # lo que buscaba mientras se elige el programa («género y clima»)
    # Identifica ESTE pedido. Reintentar la confirmación (por un error de red) no lo duplica en el
    # sitio, pero un pedido nuevo de la misma persona, meses después, es otra consulta.
    id_proceso: str = field(default_factory=lambda: uuid4().hex)


@dataclass(frozen=True)
class ConsultaInformacion:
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


def _nivel(valor: str) -> NivelAcademico | None:
    for nivel in NivelAcademico:
        if _sin_acentos(nivel.value) == _sin_acentos(valor.strip()):
            return nivel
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
    validos: dict[str, Any] = {}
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
