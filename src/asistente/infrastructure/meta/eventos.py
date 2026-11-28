"""Normalización y extracción de eventos de webhooks de Meta."""

from datetime import datetime, timezone
from typing import Any
import hashlib
import json

from asistente.application.messages import PREFIJO_CONFIRMACION, VALOR_LEGADO_CONFIRMACION
from asistente.infrastructure.meta.models import EventoMeta, MetaCuenta
from asistente.infrastructure.meta.publicaciones import codigo_de_publicacion

_TIPOS_ADJUNTO = {
    'ig_post': 'publicacion', 'share': 'publicacion',
    'ig_reel': 'reel', 'reel': 'reel', 'story_mention': 'mencion_historia',
}


def _objeto(valor: Any) -> dict[str, Any]:
    return valor if isinstance(valor, dict) else {}


def _texto(valor: Any) -> str:
    return valor.strip() if isinstance(valor, str) else ''


def _id(valor: Any) -> str:
    return str(valor) if type(valor) is int else _texto(valor)


def _referencia_media(mensaje: dict) -> tuple[str, str, str, str]:
    historia = _objeto(_objeto(mensaje.get('reply_to')).get('story'))
    historia_id = _id(historia.get('id'))
    if historia_id or _texto(historia.get('url')):
        return 'historia', historia_id, '', ''

    adjuntos = mensaje.get('attachments')
    referencia = ('', '', '', '')
    if isinstance(adjuntos, list):
        for adjunto in adjuntos:
            adjunto = _objeto(adjunto)
            tipo = _texto(adjunto.get('type'))
            if tipo not in _TIPOS_ADJUNTO:
                continue
            datos = _objeto(adjunto.get('payload'))
            media_id = next((ident for clave in (
                'ig_post_media_id', 'ig_reel_media_id', 'reel_video_id', 'story_id', 'video_id', 'media_id', 'id',
            ) if (ident := _id(datos.get(clave)))), '')
            url = _texto(datos.get('url'))
            titulo = _texto(datos.get('title'))
            if not (media_id or titulo or url):
                continue
            candidata = (_TIPOS_ADJUNTO[tipo], media_id, titulo, codigo_de_publicacion(url, solo_enlace=True))
            # Durante la transición Meta podía entregar share e ig_post para la misma publicación.
            if tipo == 'ig_post':
                return candidata
            if not referencia[0]:
                referencia = candidata
    return referencia


def _referencia_anuncio(*referrals: Any) -> tuple[str, str, str, str] | None:
    for entrada in referrals:
        referral = _objeto(entrada)
        contexto = _objeto(referral.get('ads_context_data'))
        anuncio_id = _id(referral.get('ad_id'))
        post_id = _id(contexto.get('post_id'))
        titulo = _texto(contexto.get('ad_title'))
        if referral.get('source') == 'ADS' or anuncio_id or post_id or titulo:
            return anuncio_id, post_id, _texto(referral.get('ref')), titulo
    return None


def normalizar_eventos(payload: dict[str, Any], cuenta: MetaCuenta) -> list[EventoMeta]:
    """Convierte un payload de webhook de Meta en una lista de eventos normalizados.

    Filtra eventos según las reglas del canal y cuenta configurada:
    - Objeto 'page' para Messenger, 'instagram' para Instagram.
    - entry.id y recipient.id deben ser la cuenta configurada.
    - sender.id no puede ser la cuenta configurada.
    - Procesa texto, quick replies, postbacks y referencias a contenido o anuncios.
    - Exige message.mid para mensajes y timestamp en ms válido para todo evento.
    - Los postbacks y referrals independientes sin ID usan una huella local.
    - Descarta ecos, recibos de entrega/lectura/reacciones, standby e imágenes/audio sin texto.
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
    tipo_ref, id_ref, titulo_ref, codigo_ref = _referencia_media(_objeto(msg_dict))
    if tipo_ref == 'mencion_historia' and not _texto(msg_dict.get('text')):
        return None
    anuncio = _referencia_anuncio(
        _objeto(msg_dict).get('referral'), item.get('referral'), _objeto(postback_dict).get('referral'),
    )
    post_id, ref = '', ''
    if not tipo_ref and anuncio is not None:
        anuncio_id, post_id, ref, ad_title = anuncio
        tipo_ref, id_ref, titulo_ref = 'anuncio', anuncio_id or post_id, ad_title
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
        elif tipo_ref and tipo_ref != 'anuncio':
            texto = ""
            tipo = "message"
        elif not tipo_ref and isinstance(msg_dict.get("attachments"), list) and msg_dict["attachments"]:
            # Imagen, audio o archivo sin texto: el núcleo avisa una vez que no los puede ver.
            texto, tipo, tipo_ref = "", "message", "adjunto"

    # GET_STARTED identifica el botón de inicio, mientras otros payloads son opciones del turno.
    payload_postback = ''
    if isinstance(postback_dict, dict):
        postback_mid = str(postback_dict.get("mid") or mid).strip()
        payload_val = postback_dict.get("payload")
        if _texto(payload_val):
            mid = postback_mid
            payload_postback = payload_val if _texto(payload_val) else ''
            texto = (texto or '') if tipo_ref == 'anuncio' and payload_postback == 'GET_STARTED' else payload_postback
            tipo = "postback"

    if not tipo and tipo_ref == 'anuncio':
        texto, tipo = '', 'referral'

    if texto is None or (not mid and tipo in ('message', 'quick_reply')):
        return None

    # Clave acotada aun si Meta entrega un mid largo. La identidad original queda en event_id.
    identidad = [cuenta.channel, cuenta.account_id, tipo, mid]
    if tipo == 'postback':
        # El mid puede identificar el mensaje con botones, no cada pulsación.
        identidad.extend([sender_id, ts_ms, payload_postback])
    elif tipo == 'referral':
        identidad.extend([sender_id, ts_ms, id_ref])
    key = hashlib.sha256(json.dumps(identidad).encode()).hexdigest()
    if not mid:
        mid = f'local-{tipo}-{key}'

    if tipo in ('quick_reply', 'postback') and texto == VALOR_LEGADO_CONFIRMACION:
        texto = f"{PREFIJO_CONFIRMACION}vencida"

    return EventoMeta(
        key=key,
        event_id=mid,
        channel=cuenta.channel,
        account_id=cuenta.account_id,
        user_id=sender_id,
        text=texto,
        occurred_at=occurred_at,
        referencia_tipo=tipo_ref,
        referencia_id=id_ref,
        referencia_titulo=titulo_ref,
        referencia_post_id=post_id,
        referencia_ref=ref,
        referencia_codigo=codigo_ref,
        solo_atribucion=tipo == 'referral',
    )
