"""Modelos de datos para la capa de transporte Meta (Instagram y Messenger)."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass(frozen=True)
class MetaCuenta:
    """Configuración de una cuenta o página conectada a Meta.

    Para Instagram se utiliza Instagram Login nativo (graph.instagram.com).
    Para Messenger se utiliza el token de la página (graph.facebook.com).
    """

    channel: Literal["instagram", "messenger"]
    account_id: str
    access_token: str = field(repr=False)
    app_secret: str = field(repr=False)
    verify_token: str = field(repr=False)
    api_version: str


@dataclass(frozen=True)
class EventoMeta:
    """Evento normalizado de mensaje entrante recibido vía webhook.

    Los identificadores de cuenta y destinatario quedan en este modelo de
    infraestructura; el núcleo del chat solo consume `conversation_id`.
    """

    key: str
    event_id: str
    channel: str
    account_id: str
    user_id: str
    text: str
    occurred_at: datetime
    referencia_tipo: str = ""
    referencia_id: str = ""
    referencia_titulo: str = ""
    referencia_post_id: str = ""
    referencia_ref: str = ""
    referencia_codigo: str = ""
    solo_atribucion: bool = False
    tipo_entrada: str = ""  # Vacío para eventos guardados antes de distinguir texto de pulsación.

    @property
    def conversation_id(self) -> str:
        return f"{self.channel}:{self.account_id}:{self.user_id}"


@dataclass(frozen=True)
class AnuncioMeta:
    """Anuncio de pago desde el que una persona abrió el chat. Los nombres vienen vacíos si no se pudieron leer."""

    ad_id: str
    anuncio: str = ""
    conjunto: str = ""
    campana: str = ""


@dataclass(frozen=True)
class PublicacionMeta:
    """Una publicación de la cuenta, tal como la devuelve Instagram (para elegirla en el panel)."""

    id: str
    titulo: str  # el epígrafe; puede venir vacío
    permalink: str
    tipo: str  # IMAGE, VIDEO, CAROUSEL_ALBUM…; vacío si la API no lo informa
    fecha: str  # ISO 8601 tal cual llega


@dataclass(frozen=True)
class ResultadoEnvio:
    """Resultado del intento de envío a través de la API Graph."""

    estado: Literal["enviada", "rechazada", "incierta"]
    message_id: str = ""
    codigo: str = ""
