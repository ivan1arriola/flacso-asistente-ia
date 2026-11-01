from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

from pydantic import BaseModel

from asistente.application.llm import ToolSpec
from asistente.application.respuesta import Opcion
from asistente.domain.conversacion import EventoConversacion


@dataclass(frozen=True)
class Resultado:
    """Lo que la herramienta le devuelve al modelo, más los eventos que mueven
    la máquina de estados de la conversación."""

    datos: dict[str, Any]
    eventos: tuple[EventoConversacion, ...] = ()
    # Opciones que el canal puede ofrecer a la persona (botones, lista).
    opciones: tuple[Opcion, ...] = ()
    # Si está, es la respuesta final: el agente la entrega tal cual, sin otra llamada al modelo.
    respuesta_directa: str = ""


class Tool(ABC):
    """Función invocable por el modelo: adaptador fino entre el modelo y un caso de uso.

    Valida los argumentos, llama al caso de uso y serializa el resultado.
    Todas son de solo lectura.
    """

    name: ClassVar[str]
    description: ClassVar[str]
    Input: ClassVar[type[BaseModel]]

    @classmethod
    def spec(cls) -> ToolSpec:
        return ToolSpec(
            name=cls.name,
            description=cls.description,
            parameters=cls.Input.model_json_schema(),
        )

    @abstractmethod
    async def run(self, args: Any) -> Resultado: ...
