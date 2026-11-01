from asistente.domain.institucional import Convenio, PreguntaFrecuente
from asistente.infrastructure.wordpress import texto
from asistente.infrastructure.wordpress.api import WordPressApi


class WordPressInstitucionalRepository:
    """Preguntas frecuentes y convenios, vía la REST estándar de WordPress."""

    def __init__(self, api: WordPressApi) -> None:
        self._api = api

    async def preguntas_frecuentes(self) -> list[PreguntaFrecuente]:
        filas = await self._api.get_json(
            "/wp-json/wp/v2/pregunta-frecuente", {"per_page": 100, "orderby": "menu_order", "order": "asc"}
        )
        return [
            PreguntaFrecuente(
                id=int(f["id"]),
                pregunta=texto.texto_plano(f["title"]["rendered"]),
                respuesta=texto.texto_plano(f["content"]["rendered"]),
            )
            for f in filas or []
        ]

    async def convenios(self) -> list[Convenio]:
        filas = await self._api.get_json("/wp-json/wp/v2/convenio", {"per_page": 100})
        return [
            Convenio(
                id=int(f["id"]),
                nombre=texto.texto_plano(f["title"]["rendered"]),
                descripcion=texto.texto_plano((f.get("excerpt") or {}).get("rendered")),
                url=str(f.get("link") or ""),
            )
            for f in filas or []
        ]
