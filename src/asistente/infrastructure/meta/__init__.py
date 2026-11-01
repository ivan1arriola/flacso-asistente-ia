"""Capa de infraestructura para integración con Meta (Instagram y Messenger)."""

from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.eventos import normalizar_eventos
from asistente.infrastructure.meta.models import EventoMeta, MetaCuenta, ResultadoEnvio
from asistente.infrastructure.meta.seguridad import verificar_challenge, verificar_firma

__all__ = [
    "EventoMeta",
    "MetaClient",
    "MetaCuenta",
    "ResultadoEnvio",
    "normalizar_eventos",
    "verificar_challenge",
    "verificar_firma",
]
