"""Cliente HTTP asíncrono para envío de mensajes a las APIs Graph de Meta."""

from typing import Any
import httpx

from asistente.infrastructure.meta.models import MetaCuenta, ResultadoEnvio
from asistente.interfaces.presentacion import (
    Mensaje,
    MensajeBotones,
    MensajeLista,
    MensajeRespuestasRapidas,
    MensajeTexto,
)


class MetaClient:
    """Cliente para la API Graph de Meta (Instagram y Facebook Messenger)."""

    def __init__(self, cuenta: MetaCuenta, http: httpx.AsyncClient | None = None) -> None:
        self.cuenta = cuenta
        self._propio = http is None
        self._http = http if http is not None else httpx.AsyncClient(follow_redirects=False, timeout=8.0)

    async def close(self) -> None:
        """Cierra el cliente HTTP si fue instanciado internamente."""
        if self._propio:
            await self._http.aclose()

    async def enviar(self, user_id: str, mensaje: Mensaje) -> ResultadoEnvio:
        """Envía un mensaje a un destinatario a través de la API Graph.

        Traduce las opciones y plantillas en payloads de Meta sin truncar
        silenciosamente. Clasifica el resultado en 'enviada', 'rechazada' o
        'incierta'. No efectúa reintentos automáticos ni registra datos privados.
        """
        body = self._construir_body(user_id, mensaje)
        return await self._post(f"{self._base()}/{self.cuenta.account_id}/messages", body, "message_id")

    async def responder_privado(self, comentario_id: str, texto: str) -> ResultadoEnvio:
        """Private Reply: el único mensaje que se puede mandar a quien comentó antes de que escriba."""
        body = {"recipient": {"comment_id": comentario_id}, "message": {"text": texto}}
        return await self._post(f"{self._base()}/{self.cuenta.account_id}/messages", body, "message_id")

    async def responder_publico(self, comentario_id: str, texto: str) -> ResultadoEnvio:
        """Respuesta visible debajo del comentario."""
        return await self._post(f"{self._base()}/{comentario_id}/replies", {"message": texto}, "id")

    def _base(self) -> str:
        host = "graph.instagram.com" if self.cuenta.channel == "instagram" else "graph.facebook.com"
        return f"https://{host}/{self.cuenta.api_version}"

    async def _post(self, url: str, body: dict[str, Any], campo_id: str) -> ResultadoEnvio:
        headers = {
            "Authorization": f"Bearer {self.cuenta.access_token}",
            "Content-Type": "application/json",
        }
        try:
            response = await self._http.post(url, json=body, headers=headers, follow_redirects=False)
        except httpx.TimeoutException:
            return ResultadoEnvio(estado="incierta", codigo="timeout")
        except httpx.RequestError:
            return ResultadoEnvio(estado="incierta", codigo="error_transporte")
        except Exception:
            return ResultadoEnvio(estado="incierta", codigo="error_transporte")

        if response.is_success:
            try:
                data = response.json()
                if isinstance(data, dict) and isinstance(data.get(campo_id), str) and data[campo_id].strip():
                    return ResultadoEnvio(
                        estado="enviada",
                        message_id=str(data[campo_id]),
                    )
            except Exception:
                pass
            return ResultadoEnvio(estado="incierta", codigo=f"2xx_sin_{campo_id}")

        if 400 <= response.status_code < 500:
            codigo = f"http_{response.status_code}"
            try:
                err_info = response.json().get("error", {})
                subcode = err_info.get("error_subcode") or err_info.get("code")
                if isinstance(subcode, int) and not isinstance(subcode, bool):
                    codigo = f"http_{response.status_code}:{subcode}"
            except Exception:
                pass
            return ResultadoEnvio(estado="rechazada", codigo=codigo)

        return ResultadoEnvio(estado="incierta", codigo=f"http_{response.status_code}")

    def _construir_body(self, user_id: str, mensaje: Mensaje) -> dict[str, Any]:
        """Convierte los mensajes presentados al formato Graph correspondiente."""
        msg_payload: dict[str, Any]

        if isinstance(mensaje, MensajeTexto):
            msg_payload = {"text": mensaje.texto}
        elif isinstance(mensaje, MensajeRespuestasRapidas):
            quick_replies = [
                {
                    "content_type": "text",
                    "title": o.titulo,
                    "payload": o.valor or o.titulo,
                }
                for o in mensaje.opciones
            ]
            msg_payload = {
                "text": mensaje.texto,
                "quick_replies": quick_replies,
            }
        elif isinstance(mensaje, MensajeBotones):
            buttons = []
            for o in mensaje.opciones:
                if getattr(o, "es_enlace", False) or getattr(o, "url", ""):
                    buttons.append({
                        "type": "web_url",
                        "url": o.url,
                        "title": o.titulo,
                    })
                else:
                    buttons.append({
                        "type": "postback",
                        "title": o.titulo,
                        "payload": o.valor or o.titulo,
                    })
            msg_payload = {
                "attachment": {
                    "type": "template",
                    "payload": {
                        "template_type": "button",
                        "text": mensaje.texto,
                        "buttons": buttons,
                    },
                }
            }
        elif isinstance(mensaje, MensajeLista):
            elements = []
            for el in mensaje.elementos:
                element_dict: dict[str, Any] = {
                    "title": el.titulo,
                    "buttons": [
                        {
                            "type": "postback",
                            "title": "Elegir",
                            "payload": el.valor or el.titulo,
                        }
                    ],
                }
                if getattr(el, "detalle", ""):
                    element_dict["subtitle"] = el.detalle
                elements.append(element_dict)
            msg_payload = {
                "attachment": {
                    "type": "template",
                    "payload": {
                        "template_type": "generic",
                        "elements": elements,
                    },
                }
            }
        else:
            msg_payload = {"text": getattr(mensaje, "texto", str(mensaje))}

        body: dict[str, Any] = {
            "recipient": {"id": user_id},
            "message": msg_payload,
        }

        if self.cuenta.channel == "messenger":
            body["messaging_type"] = "RESPONSE"

        return body
