"""Puertos propios de la aplicación (el LLM y el almacén de sesiones)."""

from dataclasses import dataclass, field
from typing import Protocol

from asistente.application.llm import LLMReply, Message, ToolSpec
from asistente.application.respuesta import Opcion
from asistente.domain.conversacion import EstadoConversacion


@dataclass
class Sesion:
    history: list[Message] = field(default_factory=list)
    estado: EstadoConversacion = field(default_factory=EstadoConversacion)
    # Las opciones del último mensaje enviado: valen solo para el mensaje siguiente.
    opciones: tuple[Opcion, ...] = ()


class SessionStore(Protocol):
    async def load(self, session_key: str) -> Sesion: ...

    async def save(self, session_key: str, sesion: Sesion) -> None: ...


class LLMClient(Protocol):
    """Un proveedor de IA. Las opciones propias de cada uno se configuran en su cliente."""

    async def generate(
        self,
        history: list[Message],
        system_prompt: str,
        tools: list[ToolSpec],
        forzar_herramienta: str | None = None,
        obligar_herramienta: bool = False,
    ) -> LLMReply:
        """Con `forzar_herramienta` el modelo debe llamar a esa herramienta; con
        `obligar_herramienta`, a alguna de las que se le ofrecen. En ambos casos la respuesta
        son datos estructurados, no texto libre."""
        ...
