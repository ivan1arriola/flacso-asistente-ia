"""Leer y modificar un archivo `.env` sin tocar lo que no se pidió cambiar.

Conserva comentarios, orden y el resto de las variables tal cual. La escritura es atómica y con
permisos restrictivos (0600): nunca queda un archivo a medias ni legible por otros usuarios.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from asistente.operacion.variables import VARIABLES, ErrorConfiguracion

_LINEA = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


def _valor(crudo: str) -> str:
    crudo = crudo.strip()
    if len(crudo) >= 2 and crudo[0] == crudo[-1] and crudo[0] in "\"'":
        return crudo[1:-1]
    return crudo.split(" #", 1)[0].strip()


@dataclass(frozen=True)
class ArchivoEnv:
    lineas: tuple[str, ...]
    fin_de_linea: str = "\n"

    @classmethod
    def leer(cls, ruta: Path) -> "ArchivoEnv":
        if ruta.is_symlink() or not ruta.is_file():
            raise ErrorConfiguracion(f"{ruta.name}: no existe o no es un archivo común.")
        try:
            texto = ruta.read_bytes().decode("utf-8")  # desde bytes: conserva los fin de linea
        except UnicodeDecodeError:
            raise ErrorConfiguracion(f"{ruta.name}: no está codificado en UTF-8.") from None
        return cls(tuple(texto.splitlines()), "\r\n" if "\r\n" in texto else "\n")

    def valores(self) -> dict[str, str]:
        """Las variables del archivo. Una variable permitida repetida es ambigua: se rechaza."""
        encontrados: dict[str, str] = {}
        for linea in self.lineas:
            m = _LINEA.match(linea)
            if not m or linea.lstrip().startswith("#"):
                continue
            nombre = m.group(1)
            if nombre in VARIABLES and nombre in encontrados:
                raise ErrorConfiguracion(f"{nombre} aparece más de una vez en el archivo: resolvelo a mano.")
            encontrados[nombre] = _valor(m.group(2))
        return encontrados

    def con_cambios(self, cambios: dict[str, str]) -> "ArchivoEnv":
        """Reemplaza la línea de cada variable (o la agrega al final); no toca nada más."""
        self.valores()  # rechaza duplicados antes de modificar
        lineas = list(self.lineas)
        for nombre, valor in cambios.items():
            nueva = f"{nombre}={valor}"
            for i, linea in enumerate(lineas):
                m = _LINEA.match(linea)
                if m and m.group(1) == nombre and not linea.lstrip().startswith("#"):
                    lineas[i] = nueva
                    break
            else:
                lineas.append(nueva)
        return ArchivoEnv(tuple(lineas), self.fin_de_linea)

    def texto(self) -> str:
        return self.fin_de_linea.join(self.lineas) + self.fin_de_linea


def escribir_atomico(ruta: Path, contenido: str | bytes, modo: int = 0o600) -> None:
    """Escribe en un archivo temporal creado con el modo final y lo mueve al destino.

    Escribe bytes exactos (sin traducir saltos de línea): un respaldo es una copia fiel.
    """
    datos = contenido.encode("utf-8") if isinstance(contenido, str) else contenido
    temporal = ruta.with_name(f".{ruta.name}.tmp-{os.getpid()}")
    descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), modo)
    try:
        with os.fdopen(descriptor, "wb") as f:
            f.write(datos)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporal, ruta)
    except BaseException:
        temporal.unlink(missing_ok=True)
        raise
