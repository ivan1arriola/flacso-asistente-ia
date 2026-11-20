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
from asistente.domain.comentarios import Decision, Disparador, resolver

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


async def resolver_publicacion(
    texto: str,
    publicacion: str,
    disparadores: list[Disparador],
    clasificar: Callable[[str], Awaitable[list[str]]] | None,
    *,
    desde_mensaje: bool = False,
    ids_alternativos: tuple[str, ...] = (),
    por_titulo: Callable[[], Awaitable[list[str]]] | None = None,
) -> Decision:
    if desde_mensaje:
        # Un DM concreto puede heredar el programa por defecto de la referencia sin usar
        # la respuesta configurada para el comentario público.
        disparadores = [
            d for d in disparadores
            if d.parametros.get('programa') or d.respuesta == 'elegir_programa'
        ]
        for ident in dict.fromkeys(i for i in (publicacion, *ids_alternativos) if i):
            propios = [d for d in disparadores if d.publicacion == ident]
            decision = resolver(texto, ident, propios)
            if decision.disparador or (decision.accion == 'aclarar' and not decision.pedido_generico):
                return decision
            por_defecto = resolver('información', ident, [d for d in propios if not d.palabras])
            if por_defecto.disparador:
                return por_defecto
        decision = resolver(texto, '', disparadores)
        if decision.disparador or (decision.accion == 'aclarar' and not decision.pedido_generico):
            return decision
    else:
        decision = resolver(texto, publicacion, disparadores)
        if decision.accion != 'aclarar' or not decision.pedido_generico:
            return decision

    programas = []
    if por_titulo is not None:
        try:
            programas = await por_titulo()
        except Exception:
            pass
    if not programas and clasificar is not None and publicacion:
        try:
            programas = await clasificar(publicacion)
        except Exception:
            pass
    programas = list(dict.fromkeys(programas))[:10]
    if len(programas) == 1:
        return Decision('responder', Disparador('automatico', (), 'ficha_programa', {'programa': programas[0]}))
    if programas:
        return Decision('responder', Disparador('automatico', (), 'elegir_programa', {'programas': programas}))
    return decision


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
        decision = await resolver_publicacion(
            comentario.texto, comentario.publicacion_id, await self._disparadores.activos(), self._clasificar,
        )
        if decision.accion == "ignorar":
            return None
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
