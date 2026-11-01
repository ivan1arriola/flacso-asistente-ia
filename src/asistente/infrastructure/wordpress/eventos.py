from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from asistente.domain.eventos import Evento
from asistente.infrastructure.wordpress import texto as conv
from asistente.infrastructure.wordpress.api import WordPressApi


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
            params["desde"] = desde.strftime("%Y-%m-%dT%H:%M")
        respuesta = await self._api.get_json("/wp-json/flacso-charlas/v1/eventos", params)
        items = ((respuesta or {}).get("data") or {}).get("items", [])
        return [self._evento(i) for i in items]

    def _evento(self, i: dict[str, Any]) -> Evento:
        return Evento(
            id=int(i["id"]),
            titulo=conv.texto_plano(i.get("titulo")),
            inicio=conv.fecha_hora(i.get("inicio"), self._zona),
            modalidad=str(i.get("modalidad") or ""),
            duracion_minutos=conv.entero(i.get("duracion_minutos")),
            lugar=str(i.get("lugar_nombre") or ""),
            direccion=str(i.get("direccion") or ""),
            descripcion=conv.texto_plano(i.get("descripcion")),
            url=str(i.get("evento_permalink") or i.get("post_permalink") or ""),
        )
