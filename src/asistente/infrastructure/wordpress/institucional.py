import logging
from collections.abc import Callable
from typing import Any

from asistente.domain.institucional import Convenio, PreguntaFrecuente
from asistente.infrastructure.wordpress import texto
from asistente.infrastructure.wordpress.api import WordPressApi

log = logging.getLogger(__name__)


def _titulo(fila: dict[str, Any]) -> str:
    return texto.texto_plano((fila.get("title") or {}).get("rendered"))


def _descartando[T](filas: Any, armar: Callable[[dict[str, Any]], T | None]) -> list[T]:
    """Arma cada fila; la malformada (sin id ni título) se descarta y se registra."""
    resultado = []
    for fila in filas or []:
        item = armar(fila) if isinstance(fila, dict) else None
        if item is None:
            log.warning("Ítem institucional malformado descartado")
            continue
        resultado.append(item)
    return resultado


class WordPressInstitucionalRepository:
    """Preguntas frecuentes y convenios, vía la REST estándar de WordPress."""

    def __init__(self, api: WordPressApi) -> None:
        self._api = api

    async def preguntas_frecuentes(self) -> list[PreguntaFrecuente]:
        filas = await self._api.get_json(
            "/wp-json/wp/v2/pregunta-frecuente", {"per_page": 100, "orderby": "menu_order", "order": "asc"}
        )

        def armar(f: dict[str, Any]) -> PreguntaFrecuente | None:
            id_fila, pregunta = texto.entero(f.get("id")), _titulo(f)
            if id_fila is None or not pregunta:
                return None
            respuesta = texto.texto_plano((f.get("content") or {}).get("rendered"))
            return PreguntaFrecuente(id=id_fila, pregunta=pregunta, respuesta=respuesta)

        return _descartando(filas, armar)

    async def convenios(self) -> list[Convenio]:
        filas = await self._api.get_json("/wp-json/wp/v2/convenio", {"per_page": 100})

        def armar(f: dict[str, Any]) -> Convenio | None:
            id_fila, nombre = texto.entero(f.get("id")), _titulo(f)
            if id_fila is None or not nombre:
                return None
            return Convenio(
                id=id_fila,
                nombre=nombre,
                descripcion=texto.texto_plano((f.get("excerpt") or {}).get("rendered")),
                url=str(f.get("link") or ""),
            )

        return _descartando(filas, armar)
