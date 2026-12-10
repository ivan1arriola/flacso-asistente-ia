"""Catálogo de respuestas: lo que el asistente puede decir.

En cada mensaje la IA elige UNA respuesta del catálogo y completa sus parámetros con lo que la
persona escribió; el código ejecuta la respuesta: consulta el sitio, valida, arma el texto
prehecho y las opciones y actualiza el estado de la conversación. Según su `TipoRespuesta`, la IA
puede después reemplazar el texto prehecho por uno redactado con los mismos datos.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any, ClassVar

from pydantic import BaseModel, ValidationError

from asistente.application.llm import ToolSpec
from asistente.application.respuesta import Opcion
from asistente.domain.consulta_informacion import ProcesoInformacion
from asistente.domain.conversacion import EstadoConversacion, EventoConversacion
from asistente.domain.ports import FuenteNoDisponible

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Contexto:
    """Lo que una respuesta puede saber del momento: no de la persona, sino de la conversación."""

    estado: EstadoConversacion
    conversacion_id: str
    usuario: str
    hoy: date
    primer_contacto: bool = False
    texto_usuario: str = ""


@dataclass(frozen=True)
class Salida:
    """Resultado de ejecutar una respuesta."""

    texto: str
    opciones: tuple[Opcion, ...] = ()
    eventos: tuple[EventoConversacion, ...] = ()  # mueven el estado de la conversación
    # Lleva datos personales: ni el mensaje de la persona ni este texto quedan en el historial.
    redactar: bool = False
    # El proceso de pedir más información solo cambia si `actualiza_proceso` (None = lo cierra).
    proceso: ProcesoInformacion | None = None
    actualiza_proceso: bool = False
    resumen_historial: str = ""


def _limpiar_esquema(esquema: dict[str, Any]) -> None:
    esquema.pop("title", None)
    esquema.pop("default", None)
    for clave, valor in esquema.items():
        if clave in {"properties", "patternProperties", "$defs", "dependentSchemas"}:
            for subesquema in valor.values():
                _limpiar_esquema(subesquema)
        elif clave in {"items", "additionalProperties", "not", "if", "then", "else"}:
            if isinstance(valor, dict):
                _limpiar_esquema(valor)
        elif clave in {"anyOf", "oneOf", "allOf", "prefixItems"}:
            for subesquema in valor:
                if isinstance(subesquema, dict):
                    _limpiar_esquema(subesquema)


class TipoRespuesta(StrEnum):
    """Quién escribe el texto que recibe la persona."""

    # Siempre el código: saludos, límites, contacto y el pedido de datos con su consentimiento.
    FIJA = "fija"
    # Una lista para elegir: el contenido son las opciones, que arma el código.
    SELECCION = "seleccion"
    # Datos del sitio que responden una pregunta: la IA envía la respuesta prehecha o, si no
    # alcanza, redacta una nueva con esos datos (que el código verifica antes de enviar).
    INFORMATIVA = "informativa"


class Plantilla(ABC):
    """Una respuesta del catálogo. `Params` es lo que la IA completa; `ejecutar`, lo que hace el código."""

    name: ClassVar[str]
    description: ClassVar[str]
    Params: ClassVar[type[BaseModel]]
    # Cada plantilla declara el suyo; sin declarar, el texto queda en manos del código.
    respuesta: ClassVar[TipoRespuesta] = TipoRespuesta.FIJA
    # False = solo la dispara el código (p. ej. desde un comentario); el modelo no la ve ni puede elegirla.
    para_ia: ClassVar[bool] = True

    @classmethod
    def spec(cls) -> ToolSpec:
        esquema = cls.Params.model_json_schema()
        _limpiar_esquema(esquema)
        return ToolSpec(
            name=cls.name,
            description=cls.description,
            parameters=esquema,
        )

    @abstractmethod
    async def ejecutar(self, params: Any, ctx: Contexto) -> Salida: ...


class Catalogo:
    """Las respuestas disponibles. Nunca lanza: lo que sale mal se convierte en un texto fijo."""

    def __init__(
        self,
        plantillas: list[Plantilla],
        no_entendi: Salida,
        sin_fuente: Salida,
        fallo: Salida,
    ) -> None:
        self._plantillas = {p.name: p for p in plantillas}
        self._no_entendi = no_entendi
        self._sin_fuente = sin_fuente
        self._fallo = fallo

    def specs(self) -> list[ToolSpec]:
        return [p.spec() for p in self._plantillas.values() if p.para_ia]

    def contiene(self, nombre: str) -> bool:
        plantilla = self._plantillas.get(nombre)
        return plantilla is not None and plantilla.para_ia

    def tipo_respuesta(self, nombre: str) -> TipoRespuesta:
        plantilla = self._plantillas.get(nombre)
        return plantilla.respuesta if plantilla is not None else TipoRespuesta.FIJA

    async def ejecutar(self, nombre: str, args: dict[str, Any], ctx: Contexto) -> Salida:
        plantilla = self._plantillas.get(nombre)
        if plantilla is None:
            return self._no_entendi
        try:
            params = plantilla.Params.model_validate(args)
        except ValidationError:
            return self._no_entendi
        try:
            return await plantilla.ejecutar(params, ctx)
        except FuenteNoDisponible:
            return self._sin_fuente
        except Exception:
            log.exception("Falló la respuesta %s", nombre)
            return self._fallo
