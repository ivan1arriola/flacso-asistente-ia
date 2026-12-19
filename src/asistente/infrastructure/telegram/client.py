"""Telegram (Bot API): avisos con botones y lectura de las pulsaciones por webhook.

El token de un bot viaja en la URL, y httpx registra las URLs en INFO: por eso se silencia ese registro
al crear el cliente, y ningún mensaje de error incluye la URL ni el token.
"""

import hashlib
import hmac
import logging

import httpx

log = logging.getLogger(__name__)
MAX_TEXTO = 4096  # límite de Telegram por mensaje

Botones = list[list[tuple[str, str]]]  # filas de (texto, callback_data o, si empieza con https://, enlace)


def secreto_de_webhook(token: str) -> str:
    """Secreto que Telegram devuelve en cada pulsación (cabecera X-Telegram-Bot-Api-Secret-Token)."""
    return hmac.new(token.encode(), b"flacso-asistente-webhook", hashlib.sha256).hexdigest()


def _teclado(botones: Botones | None) -> dict:
    filas = [
        [{"text": t, "url": d} if d.startswith("https://") else {"text": t, "callback_data": d} for t, d in fila]
        for fila in (botones or [])
    ]
    return {"inline_keyboard": filas}


class TelegramClient:
    def __init__(self, token: str, chat_id: str, http: httpx.AsyncClient | None = None) -> None:
        if not token or not chat_id.strip():
            raise ValueError("Telegram necesita el token del bot y el chat.")
        for nombre in ("httpx", "httpcore"):
            logging.getLogger(nombre).setLevel(logging.WARNING)
        self._base = f"https://api.telegram.org/bot{token}"
        self._token = token
        self.chat_id = chat_id.strip()
        self._propio = http is None
        self._http = http if http is not None else httpx.AsyncClient(follow_redirects=False, timeout=10.0)

    @property
    def secreto(self) -> str:
        return secreto_de_webhook(self._token)

    async def _llamar(self, metodo: str, cuerpo: dict) -> tuple[dict | None, str]:
        """(resultado, motivo). El motivo es un código corto, nunca la respuesta cruda ni el token."""
        try:
            respuesta = await self._http.post(f"{self._base}/{metodo}", json=cuerpo)
        except httpx.TimeoutException:
            return None, "timeout"
        except Exception:
            return None, "error_transporte"
        try:
            datos = respuesta.json()
        except Exception:
            datos = {}
        if respuesta.is_success:
            if isinstance(datos, dict) and datos.get("ok") is True:
                resultado = datos.get("result")
                return (resultado if isinstance(resultado, dict) else {}), ""
            return None, "respuesta_invalida"
        if isinstance(datos, dict) and "message is not modified" in str(datos.get("description", "")):
            return {}, ""  # el mensaje ya estaba como se pidió (dos toques seguidos)
        codigo = datos.get("error_code") if isinstance(datos, dict) else None
        return None, f"http_{respuesta.status_code}" + (f":{codigo}" if isinstance(codigo, int) else "")

    async def enviar(self, texto: str) -> tuple[bool, str]:
        _, motivo = await self._llamar("sendMessage", {
            "chat_id": self.chat_id, "text": texto[:MAX_TEXTO], "link_preview_options": {"is_disabled": True},
        })
        return motivo == "", motivo

    async def enviar_con_botones(self, texto: str, botones: Botones) -> tuple[int | None, str]:
        """(ID del mensaje, motivo). El ID sirve para editar el mensaje cuando alguien decide."""
        resultado, motivo = await self._llamar("sendMessage", {
            "chat_id": self.chat_id, "text": texto[:MAX_TEXTO], "link_preview_options": {"is_disabled": True},
            "reply_markup": _teclado(botones),
        })
        if resultado is None:
            return None, motivo
        mensaje_id = resultado.get("message_id")
        return (mensaje_id, "") if isinstance(mensaje_id, int) else (None, "respuesta_invalida")

    async def editar(self, mensaje_id: int, texto: str, botones: Botones | None = None) -> tuple[bool, str]:
        """Cambia el texto y los botones de un mensaje propio; sin botones, los quita."""
        _, motivo = await self._llamar("editMessageText", {
            "chat_id": self.chat_id, "message_id": mensaje_id, "text": texto[:MAX_TEXTO],
            "link_preview_options": {"is_disabled": True}, "reply_markup": _teclado(botones),
        })
        return motivo == "", motivo

    async def responder_pulsacion(self, pulsacion_id: str, texto: str = "", alerta: bool = False) -> tuple[bool, str]:
        """Apaga el «cargando» del botón y, si hay texto, lo muestra un momento (o en una ventana, con `alerta`)."""
        _, motivo = await self._llamar("answerCallbackQuery", {
            "callback_query_id": pulsacion_id, "text": texto[:190], "show_alert": alerta,
        })
        return motivo == "", motivo

    async def registrar_comandos(self, comandos: dict[str, str]) -> tuple[bool, str]:
        """Los comandos que Telegram ofrece en el menú del chat configurado."""
        _, motivo = await self._llamar("setMyCommands", {
            "commands": [{"command": c, "description": d} for c, d in comandos.items()],
            "scope": {"type": "chat", "chat_id": self.chat_id},
        })
        return motivo == "", motivo

    async def registrar_webhook(self, url: str) -> tuple[bool, str]:
        """Pide a Telegram que mande las pulsaciones de los botones y los comandos a `url`, firmados con el secreto."""
        _, motivo = await self._llamar("setWebhook", {
            "url": url, "secret_token": self.secreto, "allowed_updates": ["callback_query", "message"],
        })
        return motivo == "", motivo

    async def close(self) -> None:
        if self._propio:
            await self._http.aclose()
