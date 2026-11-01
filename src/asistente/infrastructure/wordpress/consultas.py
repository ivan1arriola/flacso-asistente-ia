"""Registro de consultas de «Más información» en el puente del plugin de FLACSO."""

import logging

import httpx

from asistente.domain.consulta_precios import ConsultaPrecios, ResultadoRegistro
from asistente.domain.programas import Categoria

log = logging.getLogger(__name__)

_RUTA = "/wp-json/flacso/v1/chatbot/consultas"


class WordPressRegistroConsultas:
    """POST autenticado con token Bearer. Los datos personales no se escriben en los logs."""

    def __init__(self, base_url: str, token: str, http: httpx.AsyncClient | None = None) -> None:
        if len(token) < 32:
            raise ValueError("FLACSO_INQUIRIES_TOKEN debe tener al menos 32 caracteres")
        self._http = http or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=8.0)
        self._token = token

    async def registrar(self, consulta: ConsultaPrecios) -> ResultadoRegistro:
        datos = consulta.datos
        payload = {
            "eventId": consulta.event_id,
            "channel": consulta.canal,
            "academic": {
                "kind": "offer" if consulta.programa.categoria is Categoria.OFERTA else "seminar",
                "id": consulta.programa.id,
            },
            "firstName": datos.nombre,
            "lastName": datos.apellido,
            "email": datos.correo,
            "country": datos.pais,
            "profession": datos.profesion,
            "educationLevel": datos.nivel_academico,
            "message": consulta.mensaje,
        }
        try:
            response = await self._http.post(
                _RUTA, json=payload, headers={"Authorization": f"Bearer {self._token}"}
            )
        except httpx.HTTPError:
            log.warning("El puente de consultas no respondió")
            return ResultadoRegistro("no_disponible")
        try:
            cuerpo = response.json()
        except ValueError:
            cuerpo = {}
        if not isinstance(cuerpo, dict):
            cuerpo = {}
        if response.status_code == 200 and cuerpo.get("ok") is True:
            return ResultadoRegistro("duplicada" if cuerpo.get("duplicate") else "registrada")
        log.warning(
            "El puente de consultas respondió %s (%s)", response.status_code, cuerpo.get("code")
        )
        return ResultadoRegistro(
            "rechazada" if response.status_code in (400, 422) else "no_disponible"
        )


class SimuladorRegistroConsultas:
    """Modo prueba: muestra qué se enviaría y no toca el sitio."""

    def __init__(self) -> None:
        self.simuladas: list[ConsultaPrecios] = []

    async def registrar(self, consulta: ConsultaPrecios) -> ResultadoRegistro:
        self.simuladas.append(consulta)
        d = consulta.datos
        log.info(
            "[modo prueba] se registraría: %s | %s %s <%s> | %s | %s | %s | evento %s...",
            consulta.programa.nombre, d.nombre, d.apellido, d.correo, d.pais, d.profesion,
            d.nivel_academico, consulta.event_id[:16],
        )
        return ResultadoRegistro("simulada")
