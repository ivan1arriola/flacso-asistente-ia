"""Normalización y extracción de eventos de webhooks de Meta."""

from datetime import datetime, timezone
from typing import Any
import hashlib
import json

from asistente.infrastructure.meta.models import EventoMeta, MetaCuenta


def normalizar_eventos(payload: dict[str, Any], cuenta: MetaCuenta) -> list[EventoMeta]:
    """Convierte un payload de webhook de Meta en una lista de eventos normalizados.

    Filtra eventos según las reglas del canal y cuenta configurada:
    - Objeto 'page' para Messenger, 'instagram' para Instagram.
    - entry.id y recipient.id deben ser la cuenta configurada.
    - sender.id no puede ser la cuenta configurada.
    - Solo procesa mensajes de texto, quick_reply.payload y postback.payload.
    - Exige message.mid para mensajes y timestamp en ms válido para todo evento.
    - Los postbacks sin ID usan una huella local de sus campos estables.
    - Descarta ecos, recibos de entrega/lectura/reacciones, standby y adjuntos sin texto.
    - Ignora entradas mal formadas sin lanzar excepciones ni registrar contenido privado.
    """
    if not isinstance(payload, dict):
        return []

    # Validar el objeto raíz esperado
    objeto_esperado = "page" if cuenta.channel == "messenger" else "instagram"
    if payload.get("object") != objeto_esperado:
        return []

    entries = payload.get("entry")
    if not isinstance(entries, list):
        return []

    eventos: list[EventoMeta] = []

    for entry in entries:
        if not isinstance(entry, dict):
            continue

        # entry.id debe coincidir con la cuenta configurada
        entry_id = str(entry.get("id", ""))
        if entry_id != cuenta.account_id:
            continue

        # Procesar messaging; ignorar standby u otras ramas
        messaging_items = entry.get("messaging")
        if not isinstance(messaging_items, list):
            continue

        for item in messaging_items:
            try:
                evento = _procesar_item(item, cuenta)
                if evento is not None:
                    eventos.append(evento)
            except Exception:
                # Entradas mal formadas se descartan silenciosamente sin loguear texto
                continue

    return eventos


def _procesar_item(item: Any, cuenta: MetaCuenta) -> EventoMeta | None:
    if not isinstance(item, dict):
        return None

    # recipient.id debe ser la cuenta configurada
    recipient = item.get("recipient")
    if not isinstance(recipient, dict):
        return None
    recipient_id = str(recipient.get("id", ""))
    if recipient_id != cuenta.account_id:
        return None

    # sender.id no puede ser la cuenta configurada ni vacío
    sender = item.get("sender")
    if not isinstance(sender, dict):
        return None
    sender_id = str(sender.get("id", ""))
    if not sender_id or sender_id == cuenta.account_id:
        return None

    # Ignorar delivery, read y reaction
    if "delivery" in item or "read" in item or "reaction" in item:
        return None

    # Ignorar ecos
    msg_dict = item.get("message")
    if isinstance(msg_dict, dict) and msg_dict.get("is_echo"):
        return None

    # Timestamp obligatorio en milisegundos válido
    raw_timestamp = item.get("timestamp")
    if raw_timestamp is None:
        return None
    try:
        ts_ms = int(raw_timestamp)
        if ts_ms <= 0:
            return None
        occurred_at = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
    except (ValueError, TypeError, OverflowError, OSError):
        return None

    postback_dict = item.get("postback")
    texto: str | None = None
    tipo: str = ""
    mid: str = ""

    # Caso 1: quick_reply o mensaje de texto dentro de message
    if isinstance(msg_dict, dict):
        mid = str(msg_dict.get("mid") or "").strip()
        qr_dict = msg_dict.get("quick_reply")
        if isinstance(qr_dict, dict) and isinstance(qr_dict.get("payload"), str):
            # quick_reply payload priorizado sobre título de message.text
            texto = qr_dict["payload"]
            tipo = "quick_reply"
        elif isinstance(msg_dict.get("text"), str) and msg_dict["text"]:
            texto = msg_dict["text"]
            tipo = "message"
        else:
            # Adjuntos sin texto u otros tipos no soportados
            texto = None

    # Caso 2: postback
    if isinstance(postback_dict, dict):
        postback_mid = str(postback_dict.get("mid") or mid).strip()
        payload_val = postback_dict.get("payload")
        if isinstance(payload_val, str) and payload_val.strip():
            mid = postback_mid
            texto = payload_val
            tipo = "postback"

    if not tipo or texto is None or (not mid and tipo != 'postback'):
        return None

    # Clave acotada aun si Meta entrega un mid largo. La identidad original queda en event_id.
    identidad = [cuenta.channel, cuenta.account_id, tipo, mid]
    if tipo == 'postback':
        # El mid puede identificar el mensaje con botones, no cada pulsación.
        identidad.extend([sender_id, ts_ms, texto])
    key = hashlib.sha256(json.dumps(identidad).encode()).hexdigest()
    if not mid:
        mid = 'local-postback-' + key

    return EventoMeta(
        key=key,
        event_id=mid,
        channel=cuenta.channel,
        account_id=cuenta.account_id,
        user_id=sender_id,
        text=texto,
        occurred_at=occurred_at,
    )
