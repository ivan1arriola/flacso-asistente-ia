"""Los cambios preparados que todavía no se aplicaron.

Viven en un archivo al lado del `.env` (`.env.pendiente`, modo 0600). Preparar un cambio no
modifica la configuración activa ni reinicia nada: eso lo hace `aplicar`, con la huella de lo que
se revisó.
"""

import hashlib
from pathlib import Path

from asistente.operacion.archivo_env import ArchivoEnv, escribir_atomico
from asistente.operacion.variables import VARIABLES, enmascarar, validar_cambios


class Pendiente:
    def __init__(self, ruta_env: Path) -> None:
        self.ruta = ruta_env.with_name(ruta_env.name + ".pendiente")
        self._ruta_env = ruta_env

    def existe(self) -> bool:
        return self.ruta.is_file()

    def leer(self) -> dict[str, str]:
        """Los cambios pendientes, vueltos a validar: el archivo pudo editarse a mano."""
        if not self.existe():
            return {}
        return validar_cambios(ArchivoEnv.leer(self.ruta).valores())

    def guardar(self, cambios: dict[str, str]) -> None:
        """Suma los cambios a los que ya había (sin mostrar ni conservar nada en otro lado)."""
        total = {**self.leer(), **validar_cambios(cambios)}
        escribir_atomico(self.ruta, self._texto(total))

    def descartar(self) -> None:
        self.ruta.unlink(missing_ok=True)

    def huella(self) -> str:
        """Identifica ESTE contenido: `aplicar` solo actúa sobre lo que se revisó."""
        return hashlib.sha256(self._texto(self.leer()).encode()).hexdigest()[:12]

    def comparar_con_activa(self) -> list[tuple[str, str, str]]:
        """(variable, valor actual, valor nuevo), con las claves enmascaradas."""
        activos = ArchivoEnv.leer(self._ruta_env).valores() if self._ruta_env.is_file() else {}
        filas = []
        for nombre, nuevo in self.leer().items():
            variable = VARIABLES[nombre]
            filas.append(
                (
                    nombre,
                    enmascarar(activos.get(nombre, ""), variable.secreta),
                    enmascarar(nuevo, variable.secreta),
                )
            )
        return filas

    @staticmethod
    def _texto(cambios: dict[str, str]) -> str:
        return "".join(f"{n}={cambios[n]}\n" for n in VARIABLES if n in cambios)
