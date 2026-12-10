"""Proceso «pedir más información»: recopila los datos del formulario web de «Más información».

Los campos y sus límites son los del formulario del plugin (`flacso-consultas.php`).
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

# Mismas opciones que el formulario web (el valor «Otro» se reemplaza por el país real).
PAISES = (
    "Uruguay", "Argentina", "Bolivia", "Brasil", "Chile", "Colombia", "Costa Rica", "Cuba",
    "Ecuador", "El Salvador", "Guatemala", "Haití", "Honduras", "México", "Nicaragua",
    "Panamá", "Paraguay", "Perú", "República Dominicana", "Venezuela",
)


# La gente contesta con su ciudad («Montevideo»): se traduce al país. Solo nombres que no son ambiguos
# entre países de la lista (por eso no figuran «La Paz» ni «San José»).
CIUDADES = {
    "Uruguay": (
        "montevideo", "canelones", "maldonado", "punta del este", "salto", "paysandu", "rivera", "colonia",
        "colonia del sacramento", "tacuarembo", "rocha", "melo", "artigas", "durazno", "florida", "minas",
        "mercedes", "fray bentos", "treinta y tres", "trinidad", "dolores", "las piedras", "pando",
        "ciudad de la costa", "san carlos", "young", "carmelo", "nueva helvecia",
    ),
    "Argentina": ("buenos aires", "caba", "cordoba", "rosario", "mendoza", "la plata", "tucuman",
                  "mar del plata", "salta", "santa fe", "neuquen", "bariloche", "ushuaia"),
    "Chile": ("santiago", "santiago de chile", "valparaiso", "vina del mar", "concepcion", "temuco"),
    "Perú": ("lima", "cusco", "arequipa", "trujillo"),
    "Colombia": ("bogota", "medellin", "cali", "barranquilla", "cartagena"),
    "Ecuador": ("quito", "guayaquil", "cuenca"),
    "Paraguay": ("asuncion", "ciudad del este", "encarnacion"),
    "Venezuela": ("caracas", "maracaibo", "valencia", "barquisimeto"),
    "Brasil": ("sao paulo", "rio de janeiro", "brasilia", "porto alegre", "curitiba"),
    "México": ("ciudad de mexico", "cdmx", "guadalajara", "monterrey", "puebla"),
    "Bolivia": ("santa cruz de la sierra", "cochabamba", "sucre", "el alto"),
}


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


def _pais(valor: str) -> str | None:
    limpio = _texto(valor, 2, 100)
    if limpio is None:
        return None
    # «Montevideo, Uruguay»: vale lo último; «Montevideo» solo: se traduce a su país.
    for candidato in (limpio, limpio.rsplit(",", 1)[-1].strip()):
        buscado = _sin_acentos(candidato)
        for conocido in PAISES:
            if _sin_acentos(conocido) == buscado:
                return conocido
        for pais, ciudades in CIUDADES.items():
            if buscado in ciudades:
                return pais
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
