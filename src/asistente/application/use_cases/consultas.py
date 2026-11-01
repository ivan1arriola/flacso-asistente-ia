import hashlib
import logging

from asistente.domain.consulta_precios import ConsultaPrecios, ProcesoPrecios, ResultadoRegistro
from asistente.domain.ports import RegistroConsultas

log = logging.getLogger(__name__)


class RegistrarConsultaPrecios:
    """Registra la consulta de «Más información» de un programa. Nunca lanza."""

    def __init__(self, registro: RegistroConsultas) -> None:
        self._registro = registro

    async def ejecutar(self, proceso: ProcesoPrecios, canal: str, usuario: str) -> ResultadoRegistro:
        programa = proceso.programa
        if programa is None or proceso.datos.faltantes():
            return ResultadoRegistro("rechazada")
        consulta = ConsultaPrecios(
            event_id=_event_id(canal, usuario, programa.categoria.value, programa.id, proceso.datos.correo),
            canal=canal,
            programa=programa,
            datos=proceso.datos,
            mensaje=f"Solicita información y valores de «{programa.nombre}» desde el asistente.",
        )
        try:
            return await self._registro.registrar(consulta)
        except Exception:
            log.exception("Falló el registro de la consulta")
            return ResultadoRegistro("no_disponible")


def _event_id(canal: str, usuario: str, categoria: str, programa_id: int, correo: str) -> str:
    """Estable: reintentar la misma consulta no la duplica en el sitio."""
    base = ":".join([canal, usuario, categoria, str(programa_id), correo])
    return "metabot-" + hashlib.sha256(base.encode()).hexdigest()
