"""Registro de consultas de «Más información» en el puente del plugin de FLACSO."""

import logging
from collections import deque

import httpx

from asistente.domain.consulta_informacion import ConsultaInformacion, ResultadoRegistro
from asistente.domain.programas import Categoria
from asistente.infrastructure.atribucion import obtener_anuncio, obtener_origen

log = logging.getLogger(__name__)

_RUTA = "/wp-json/flacso/v1/chatbot/consultas"


class WordPressRegistroConsultas:
    """POST autenticado con token Bearer. Los datos personales no se escriben en los logs."""

    def __init__(self, base_url: str, token: str, http: httpx.AsyncClient | None = None) -> None:
        if len(token) < 32:
            raise ValueError("FLACSO_INQUIRIES_TOKEN debe tener al menos 32 caracteres")
        self._http = http or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=8.0)
        self._token = token

    async def registrar(self, consulta: ConsultaInformacion) -> ResultadoRegistro:
        datos = consulta.datos
        payload = {
            "eventId": consulta.event_id,
            "channel": obtener_origen(),
            "academic": {
                "kind": "offer" if consulta.programa.categoria is Categoria.OFERTA else "seminar",
                "id": consulta.programa.id,
            },
            "firstName": datos.nombre,
            "lastName": datos.apellido,
            "email": datos.correo,
            "country": datos.pais,
            "profession": datos.profesion,
            "educationLevel": datos.nivel_academico.value if datos.nivel_academico else "",
            "message": consulta.mensaje,
        }
        if (anuncio := obtener_anuncio()):
            # Anuncio de pago de origen (ids y nombres). El puente lo ignora hasta que lo soporte.
            payload["adAttribution"] = anuncio
        if consulta.programa.categoria is Categoria.OFERTA:
            # El resumen de confirmación de una oferta muestra el aviso de comunicaciones (AVISO_CONSENTIMIENTO).
            payload["marketingConsentGranted"] = True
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

    async def close(self) -> None:
        await self._http.aclose()


class SimuladorRegistroConsultas:
    """Modo prueba: muestra qué programa se consultaría y no envía nada, sin datos personales."""

    def __init__(self) -> None:
        # Solo para pruebas; acotada para no acumular datos personales en memoria.
        self.simuladas: deque[ConsultaInformacion] = deque(maxlen=50)

    async def registrar(self, consulta: ConsultaInformacion) -> ResultadoRegistro:
        self.simuladas.append(consulta)
        log.info(
            "[modo prueba] se registraría: %s | evento %s...",
            consulta.programa.nombre,
            consulta.event_id[:16],
        )
        return ResultadoRegistro("simulada")

    async def close(self) -> None:
        return None
