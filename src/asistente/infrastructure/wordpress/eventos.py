import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from asistente.domain.eventos import Evento
from asistente.infrastructure.wordpress import texto as conv
from asistente.infrastructure.wordpress.api import WordPressApi

log = logging.getLogger(__name__)


class WordPressEventosRepository:
    """Implementa EventosRepository con flacso-charlas/v1."""

    def __init__(self, api: WordPressApi, zona: ZoneInfo) -> None:
        self._api = api
        self._zona = zona

    async def listar(
        self, *, texto: str | None, desde: datetime | None, limite: int
    ) -> list[Evento]:
        params: dict[str, Any] = {"per_page": min(100, limite * 4), "order": "asc"}
        if texto:
            params["search"] = texto
        if desde:
            local = desde.astimezone(self._zona) if desde.tzinfo else desde  # el sitio filtra por día local
            params["desde"] = local.strftime("%Y-%m-%dT00:00")
        respuesta = await self._api.get_json("/wp-json/flacso-charlas/v1/eventos", params)
        items = ((respuesta or {}).get("data") or {}).get("items", [])
        eventos = []
        for i in items:
            id_evento = conv.entero(i.get("id")) if isinstance(i, dict) else None
            if id_evento is None:
                log.warning("Evento malformado descartado")
                continue
            if str(i.get("estado") or "").strip().lower() == "cancelado":
                continue
            eventos.append(self._evento(id_evento, i))
        return eventos

    def _evento(self, id_evento: int, i: dict[str, Any]) -> Evento:
        inscripcion = i.get("inscripcion")
        inscripcion = inscripcion if isinstance(inscripcion, dict) else {}
        return Evento(
            id=id_evento,
            titulo=conv.texto_plano(i.get("titulo")),
            inicio=conv.fecha_hora(i.get("inicio"), self._zona),
            modalidad=str(i.get("modalidad") or ""),
            duracion_minutos=conv.entero(i.get("duracion_minutos")),
            lugar=str(i.get("lugar_nombre") or ""),
            direccion=str(i.get("direccion") or ""),
            descripcion=conv.texto_plano(i.get("descripcion")),
            url=str(i.get("evento_permalink") or i.get("post_permalink") or ""),
            inscripcion_url=str(inscripcion.get("url") or ""),
            inscripcion_abierta=conv.booleano(inscripcion.get("abierta")),
            estado=str(i.get("estado") or ""),
            gratuito=conv.booleano(i.get("gratuito")),
        )
