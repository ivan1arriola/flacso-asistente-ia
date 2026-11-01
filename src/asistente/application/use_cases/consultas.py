import hashlib
import logging

from asistente.domain.consulta_informacion import ConsultaInformacion, ProcesoInformacion, ResultadoRegistro
from asistente.domain.ports import RegistroConsultas

log = logging.getLogger(__name__)


class RegistrarConsultaInformacion:
    """Registra la consulta de «Más información» de un programa. Nunca lanza."""

    def __init__(self, registro: RegistroConsultas) -> None:
        self._registro = registro

    async def ejecutar(
        self, proceso: ProcesoInformacion, conversacion_id: str, usuario: str
    ) -> ResultadoRegistro:
        programa = proceso.programa
        if programa is None or proceso.datos.faltantes():
            return ResultadoRegistro("rechazada")
        consulta = ConsultaInformacion(
            event_id=_event_id(
                conversacion_id, programa.categoria.value, programa.id, proceso.datos.correo,
                proceso.id_proceso,
            ),
            conversacion_id=conversacion_id,
            programa=programa,
            datos=proceso.datos,
            mensaje=f"Solicita más información (fechas, precios, etc.) de «{programa.nombre}» desde el asistente.",
        )
        try:
            return await self._registro.registrar(consulta)
        except Exception:
            log.exception("Falló el registro de la consulta")
            return ResultadoRegistro("no_disponible")


def _event_id(
    conversacion_id: str, categoria: str, programa_id: int, correo: str, id_proceso: str
) -> str:
    """Estable dentro de un mismo pedido: reintentar la confirmación no lo duplica en el sitio.

    La preimagen y su prefijo se conservan para no cambiar identidades ya registradas.
    """
    base = ":".join([conversacion_id, categoria, str(programa_id), correo, id_proceso])
    return "metabot-" + hashlib.sha256(base.encode()).hexdigest()
