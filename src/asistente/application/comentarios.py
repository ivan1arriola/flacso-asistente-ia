"""Comentario público → mensaje privado y respuesta en el comentario.

Decide el código, no la IA: las palabras clave (`domain/comentarios.py`) eligen una respuesta del
catálogo y sus parámetros. El mensaje privado es esa respuesta, armada con datos reales. No conoce
canales ni Meta: recibe un comentario normalizado y devuelve qué decir.
"""

from dataclasses import dataclass, replace
from typing import Protocol, Callable, Awaitable

from pydantic import ValidationError

from asistente.application.agent import Agent
from asistente.application.heuristicas import es_trivial
from asistente.application.messages import IncomingMessage
from asistente.application.ports import Sesion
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
from asistente.domain.comentarios import (
    PEDIDOS_DE_PRECIO, PEDIDOS_GENERICOS, Decision, Disparador, es_pregunta, normalizar, resolver,
)
from asistente.domain.programas import Foco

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
_PEDIDOS_DE_APERTURA = frozenset(PEDIDOS_GENERICOS).difference(PEDIDOS_DE_PRECIO)


def es_apertura_referencia(texto: str) -> bool:
    return not texto.strip() or normalizar(texto) in _PEDIDOS_DE_APERTURA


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


@dataclass(frozen=True)
class Vinculos:
    """Con qué está vinculada una publicación: títulos de programas y ids de eventos (lo confirmó una persona)."""

    programas: tuple[str, ...] = ()
    eventos: tuple[int, ...] = ()


def decision_de_vinculos(v: Vinculos) -> Decision | None:
    """Un programa → su ficha; varios → opciones; con eventos → programas y enlaces de inscripción."""
    if v.eventos:
        return Decision('responder', Disparador('automatico', (), 'vinculos_publicacion',
                                                {'programas': list(v.programas[:10]), 'eventos': list(v.eventos[:10])}))
    if len(v.programas) == 1:
        return Decision('responder', Disparador('automatico', (), 'ficha_programa', {'programa': v.programas[0]}))
    if v.programas:
        return Decision('responder', Disparador('automatico', (), 'elegir_programa', {'programas': list(v.programas[:10])}))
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
    por_etiquetas: Callable[[], Awaitable[Vinculos]] | None = None,
) -> Decision:
    if desde_mensaje:
        de_programa = [d for d in disparadores if d.parametros.get('programa') or d.respuesta == 'elegir_programa']
        aplicables = disparadores if es_apertura_referencia(texto) else de_programa
        for ident in dict.fromkeys(i for i in (publicacion, *ids_alternativos) if i):
            propios = [d for d in aplicables if d.publicacion == ident]
            decision = resolver(texto, ident, propios)
            if decision.disparador or (decision.accion == 'aclarar' and not decision.pedido_generico):
                return decision
            por_defecto = resolver('información', ident, [d for d in propios if not d.palabras])
            if por_defecto.disparador:
                return por_defecto
        # Los disparadores globales aportan contexto de programa para un DM con referencia.
        decision = resolver(texto, '', de_programa)
        if decision.disparador or (decision.accion == 'aclarar' and not decision.pedido_generico):
            return decision
    else:
        decision = resolver(texto, publicacion, disparadores)
        if decision.accion != 'aclarar' or not decision.pedido_generico:
            return decision

    # Sin un disparador explícito, lo que una persona vinculó a la publicación va antes que el epígrafe y la IA.
    if por_etiquetas is not None:
        try:
            if vinculada := decision_de_vinculos(await por_etiquetas()):
                return vinculada
        except Exception:
            pass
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
                 clasificar: Callable[[str], Awaitable[list[str]]] | None = None,
                 etiquetas: Callable[[str], Awaitable[Vinculos]] | None = None,
                 foco: Callable[[str], Awaitable[Foco | None]] | None = None) -> None:
        self._agent = agent
        self._disparadores = disparadores
        self._clasificar = clasificar
        self._etiquetas = etiquetas
        self._foco = foco  # nombre de programa → su foco; sin él, siempre se abre con la ficha general

    async def _foco_de_la_pregunta(self, disparador: Disparador | None, texto: str) -> Foco | None:
        """El programa de la publicación, si la persona preguntó algo concreto (no un saludo ni «info»)."""
        # Una palabra clave configurada por el equipo (con `palabras`) conserva su respuesta fija.
        if (self._foco is None or disparador is None or disparador.palabras
                or disparador.respuesta != "ficha_programa" or es_apertura_referencia(texto) or es_trivial(texto)):
            return None
        try:
            return await self._foco(disparador.parametros["programa"])
        except Exception:
            return None

    async def ejecutar(
        self, comentario: Comentario, *,
        preparar: Callable[[Atencion, Sesion], Awaitable[None]] | None = None,
    ) -> Atencion | None:
        """None = no corresponde abrir una conversación (felicitaciones, debates, otros)."""
        activos = await self._disparadores.activos()

        async def resolver_para(texto: str) -> Decision:
            return await resolver_publicacion(
                texto, comentario.publicacion_id, activos, self._clasificar,
                por_etiquetas=(lambda: self._etiquetas(comentario.publicacion_id)) if self._etiquetas else None,
            )

        decision = await resolver_para(comentario.texto)
        if decision.accion == "ignorar" and self._foco is not None and es_pregunta(comentario.texto):
            # Una duda sin palabra clave solo se contesta si la publicación es de un solo programa.
            decision = await resolver_para("información")
            d = decision.disparador
            if not (d and d.respuesta == "ficha_programa" and not d.palabras):
                return None
        if decision.accion == "ignorar":
            return None
        mensaje = IncomingMessage(
            conversation_id=comentario.conversation_id,
            user_id=comentario.user_id,
            text=vistas.TEXTO_COMENTARIO_ORIGEN,
        )
        disparador = decision.disparador

        def armar_atencion(respuesta: Respuesta) -> Atencion:
            if disparador is not None:
                if disparador.respuesta == "elegir_programa":
                    texto = f"{vistas.TEXTO_COMENTARIO_SALUDO} {respuesta.texto}"
                else:
                    texto = f"{vistas.TEXTO_COMENTARIO_APERTURA}\n\n{respuesta.texto}"
                respuesta = Respuesta(texto, respuesta.opciones)
            return Atencion(respuesta, vistas.TEXTO_COMENTARIO_PUBLICO)

        async def preparar_turno(respuesta: Respuesta, sesion: Sesion | None) -> None:
            assert preparar is not None and sesion is not None
            await preparar(armar_atencion(respuesta), sesion)

        if disparador is None:
            respuesta = Respuesta(vistas.TEXTO_COMENTARIO_ACLARAR, vistas.MENU_INICIAL)
            await self._agent.registrar_apertura(mensaje, respuesta, preparar=preparar_turno if preparar else None)
        elif foco := await self._foco_de_la_pregunta(disparador, comentario.texto):
            # Como un mensaje desde un anuncio: el programa va en foco y se contesta lo que preguntó.
            respuesta = await self._agent.responder(
                replace(mensaje, text=comentario.texto, foco=foco, origen=vistas.TEXTO_COMENTARIO_ORIGEN),
                preparar=preparar_turno if preparar else None,
            )
        else:
            respuesta = await self._agent.abrir(
                mensaje, disparador.respuesta, dict(disparador.parametros), preparar=preparar_turno if preparar else None,
            )
        return armar_atencion(respuesta)
