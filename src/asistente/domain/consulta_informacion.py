"""Proceso «pedir más información»: recopila nombre, apellido y correo.

Son menos campos que el formulario web (pedir todos traía problemas en el chat); los límites son los
del formulario del plugin (`flacso-consultas.php`), cuya API acepta el resto vacío.
El dominio solo valida y lleva la cuenta de lo que falta; no habla con ningún sistema.
"""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any, Literal

from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from asistente.domain.programas import Categoria, Foco

ETIQUETAS = {
    "nombre": "nombre",
    "apellido": "apellido",
    "correo": "correo electrónico",
}
CAMPOS = tuple(ETIQUETAS)

_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s.]+$")


def enlace_de_carta(programa: Foco) -> str:
    """Enlace a la carta de una oferta (`<url>/carta`, como en el plugin), sin atribución.

    Conserva los parámetros que la URL ya traiga. Solo las ofertas con inscripción abierta
    tienen carta para mostrar; si no, vacío.
    """
    if programa.categoria is Categoria.OFERTA and programa.inscripcion_abierta and programa.url:
        partes = urlsplit(programa.url)
        ruta = partes.path.rstrip("/") + "/carta"
        return urlunsplit((partes.scheme, partes.netloc, ruta, partes.query, ""))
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

    def faltantes(self) -> list[str]:
        """Los datos que todavía no están."""
        return [campo for campo in CAMPOS if not getattr(self, campo)]


@dataclass(frozen=True)
class ProcesoInformacion:
    etapa: EtapaInformacion
    datos: DatosContacto
    programa: Foco | None = None
    consulta: str = ""  # lo que buscaba mientras se elige el programa («género y clima»)
    # Identifica ESTE pedido. Reintentar la confirmación (por un error de red) no lo duplica en el
    # sitio, pero un pedido nuevo de la misma persona, meses después, es otra consulta.
    id_proceso: str = field(default_factory=lambda: uuid4().hex)
    # True si se intentó confirmar y el sitio no respondió con certeza (timeout / 5xx).
    registro_incierto: bool = False
    # True si la etapa de confirmación venció por inactividad y debe revisarse el resumen de nuevo.
    confirmacion_expirada: bool = False
    # Identifica el resumen vigente. Vacío en sesiones legadas o si se respondió otra consulta.
    id_resumen: str = ""

    @property
    def en_correccion(self) -> bool:
        """Se preguntó qué dato corregir: tiene todos los datos y todavía no hay un resumen vigente."""
        return (
            self.etapa is EtapaInformacion.RECOPILANDO
            and self.programa is not None
            and not self.datos.faltantes()
            and not self.confirmacion_expirada
        )


@dataclass(frozen=True)
class ConsultaInformacion:
    """Lo que se registra en el sitio al confirmar."""

    event_id: str
    conversacion_id: str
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
    limpio = valor.strip().lower().rstrip(".,;:!?")
    return limpio if len(limpio) <= 100 and _CORREO.match(limpio) else None


def extraer_correos(texto: str) -> list[str]:
    encontrados = []
    # Reemplazar comas, puntos y comas, y paréntesis por espacios para separar correctamente
    texto_limpio = texto.replace(",", " ").replace(";", " ").replace("(", " ").replace(")", " ").replace('"', " ").replace("'", " ")
    for palabra in texto_limpio.split():
        c = _correo(palabra)
        if c and c not in encontrados:
            encontrados.append(c)
    return encontrados


_MARCADORES_VARIAS_PERSONAS = (
    "dos personas",
    "varias personas",
    "para dos",
    "ambos",
    "ambas",
    "y para ",
    "somos ",
    "otra persona",
    "mi colega",
    "mi companero",
    "mi companera",
)
_PATRON_VARIOS_NOMBRES = re.compile(r"\bpara\b.+\by\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+")


def es_identidad_compuesta(valor: str) -> bool:
    """Detecta si un nombre o apellido agrupa a más de una persona."""
    limpio = " ".join(valor.casefold().split())
    if not limpio:
        return False
    return any(sep in limpio for sep in (",", ";", "/", " y "))


def menciona_varias_personas(texto: str, nuevos: dict[str, str] | None = None) -> bool:
    """Detecta si el mensaje o los datos extraídos refieren a más de una persona titular."""
    fuente = nuevos or {}
    if any(es_identidad_compuesta(fuente.get(campo, "")) for campo in ("nombre", "apellido")):
        return True
    limpio = _sin_acentos(" ".join(texto.split()))
    if any(marcador in limpio for marcador in _MARCADORES_VARIAS_PERSONAS):
        return True
    return bool(_PATRON_VARIOS_NOMBRES.search(texto))


_VALIDADORES = {
    "nombre": lambda v: _texto(v, 2, 50),
    "apellido": lambda v: _texto(v, 2, 50),
    "correo": _correo,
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
