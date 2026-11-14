"""Comentario público → mensaje privado y respuesta en el comentario.

Decide el código, no la IA: las palabras clave (`domain/comentarios.py`) eligen una respuesta del
catálogo y sus parámetros. El mensaje privado es esa respuesta, armada con datos reales. No conoce
canales ni Meta: recibe un comentario normalizado y devuelve qué decir.
"""

from dataclasses import dataclass
from typing import Protocol, Callable, Awaitable

from pydantic import ValidationError

from asistente.application.agent import Agent
from asistente.application.messages import IncomingMessage
from asistente.application.respuesta import Respuesta
from asistente.application.respuestas import vistas
from asistente.application.respuestas.institucional import (
    PlantillaContacto,
    PlantillaConvenios,
    PlantillaEventos,
    PlantillaPreguntasFrecuentes,
)
from asistente.application.respuestas.programas import (
    PlantillaBuscarProgramas,
    PlantillaElegirPrograma,
    PlantillaFichaPrograma,
    PlantillaProximasConvocatorias,
)
from asistente.domain.comentarios import Disparador, resolver

# Solo respuestas de lectura. «pedir_informacion» no: pide datos personales y la persona
# todavía no escribió nada en privado.
_PERMITIDAS = {
    p.name: p.Params
    for p in (
        PlantillaFichaPrograma, PlantillaBuscarProgramas, PlantillaProximasConvocatorias,
        PlantillaEventos, PlantillaPreguntasFrecuentes, PlantillaConvenios, PlantillaContacto,
        PlantillaElegirPrograma,
    )
}
RESPUESTAS_PERMITIDAS = tuple(_PERMITIDAS)


def validar_disparador(d: Disparador) -> str | None:
    """Motivo por el que no se puede guardar, o None si está bien."""
    if not d.id.strip():
        return "Falta el identificador."
    if d.respuesta not in _PERMITIDAS:
        return f"La respuesta debe ser una de: {', '.join(RESPUESTAS_PERMITIDAS)}."
    try:
        _PERMITIDAS[d.respuesta].model_validate(d.parametros)
    except ValidationError:
        return "Los parámetros no corresponden a esa respuesta."
    if not d.palabras and not d.publicacion:
        return "Sin palabras clave hace falta indicar la publicación (programa por defecto)."
    if any(not p.strip() for p in d.palabras):
        return "Hay una palabra clave vacía."
    return None


class RepositorioDisparadores(Protocol):
    async def activos(self) -> list[Disparador]: ...


@dataclass(frozen=True)
class Comentario:
    comentario_id: str
    publicacion_id: str
    conversation_id: str  # la que continuará por mensaje privado
    user_id: str
    texto: str


@dataclass(frozen=True)
class Atencion:
    privado: Respuesta
    publico: str


class AtenderComentario:
    def __init__(self, agent: Agent, disparadores: RepositorioDisparadores,
                 clasificar: Callable[[str], Awaitable[list[str]]] | None = None) -> None:
        self._agent = agent
        self._disparadores = disparadores
        self._clasificar = clasificar

    async def ejecutar(self, comentario: Comentario) -> Atencion | None:
        """None = no corresponde abrir una conversación (felicitaciones, debates, otros)."""
        decision = resolver(
            comentario.texto, comentario.publicacion_id, await self._disparadores.activos()
        )
        if decision.accion == "ignorar":
            return None
        if decision.accion == "aclarar" and decision.pedido_generico and self._clasificar:
            try:
                programas = list(dict.fromkeys(await self._clasificar(comentario.publicacion_id)))[:10]
            except Exception:
                programas = []
            if programas:
                nombre = 'ficha_programa' if len(programas) == 1 else 'elegir_programa'
                parametros = {'programa': programas[0]} if len(programas) == 1 else {'programas': programas}
                from asistente.domain.comentarios import Decision
                decision = Decision('responder', Disparador('automatico', (), nombre, parametros))
        mensaje = IncomingMessage(
            conversation_id=comentario.conversation_id,
            user_id=comentario.user_id,
            text=vistas.TEXTO_COMENTARIO_ORIGEN,
        )
        if decision.accion == "aclarar":
            respuesta = Respuesta(vistas.TEXTO_COMENTARIO_ACLARAR, vistas.MENU_INICIAL)
            await self._agent.registrar_apertura(mensaje, respuesta)
        else:
            d = decision.disparador
            interna = await self._agent.abrir(mensaje, d.respuesta, dict(d.parametros))
            # La lista de propuestas ya es una pregunta: no lleva «Esto es lo que encontramos».
            if d.respuesta == "elegir_programa":
                texto = f"{vistas.TEXTO_COMENTARIO_SALUDO} {interna.texto}"
            else:
                texto = f"{vistas.TEXTO_COMENTARIO_APERTURA}\n\n{interna.texto}"
            respuesta = Respuesta(texto, interna.opciones)
        return Atencion(respuesta, vistas.TEXTO_COMENTARIO_PUBLICO)
