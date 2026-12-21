"""Coordina el transporte externo sin introducir sus detalles en el chat."""

import asyncio
from collections import OrderedDict
import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from asistente.application.agent import PrepararRespuesta
from asistente.application.clasificacion_publicaciones import clasificar_publicacion
from asistente.application.comentarios import (
    RepositorioDisparadores, Vinculos, es_apertura_referencia, resolver_publicacion,
)
from asistente.application.deteccion_bot import (
    INTERROGATIVOS, VERBOS_SOLICITUD, contiene_frase as _contiene_frase, es_respuesta_automatica as _es_respuesta_automatica,
)
from asistente.application.formato import enmascarar_datos_personales
from asistente.application.heuristicas import es_trivial, tipo_trivial
from asistente.application.messages import IncomingMessage, PREFIJO_CONFIRMACION, VALOR_LEGADO_CONFIRMACION
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion, Respuesta
from asistente.application.respuestas import vistas
from asistente.application.respuestas.parametros import a_tipo
from asistente.application.use_cases.programas import BuscarProgramas, ObtenerPrograma, ResolverPrograma
from asistente.domain.comentarios import PEDIDOS_GENERICOS, normalizar as normalizar_comentario
from asistente.domain.ports import FuenteNoDisponible, ProgramasRepository
from asistente.domain.programas import Foco
from asistente.infrastructure.atribucion import contexto_anuncio, contexto_origen
from asistente.infrastructure.meta.models import AnuncioMeta, EventoMeta
from asistente.infrastructure.meta.publicaciones import codigo_de_publicacion
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.interfaces.atribucion import atribuir_respuesta
from asistente.interfaces.meta.rechazos import VigiaRechazos
from asistente.interfaces.presentacion import (
    Mensaje, MensajeBotones, MensajeLista, MensajeRespuestasRapidas, MensajeTexto, presentador_de,
)

log = logging.getLogger(__name__)
_TIPOS = {t.__name__: t for t in (MensajeTexto, MensajeBotones, MensajeLista, MensajeRespuestasRapidas)}
_VENTANA_SALUDO_REPETIDO = timedelta(seconds=30)
_MAX_SALUDOS_SEGUIDOS = 2
_MAX_CONVERSACIONES_SALUDO = 1024
_ANCLAS_SALUDO = frozenset({
    "hola", "holi", "holis", "ola", "buenas", "buenos", "buen", "buena", "hey", "ey", "saludos",
})
_CORTESIA_SALUDO = frozenset({
    "dias", "dia", "tardes", "noches", "tal", "que", "como", "estas", "estan", "andas", "va",
    "gracias", "muchas", "muchisimas", "mil", "por", "comunicarte", "contactarte", "contactarnos",
    "escribirnos", "escribir", "tu", "su", "mensaje", "con", "nosotros", "equipo", "flacso",
    "todos", "todas", "a", "y", "un", "muy", "en", "breve", "pronto", "te", "le", "les",
    "responderemos", "atenderemos", "podemos", "puedo", "ayudarte", "ayudar",
})
_VERBOS_SOLICITUD_MENCION = VERBOS_SOLICITUD
_INTERROGATIVOS_MENCION = INTERROGATIVOS
_ELOGIOS_MENCION = frozenset({
    "lindo", "linda", "bueno", "buena", "excelente", "genial", "hermoso", "hermosa",
    "interesante", "gran", "maravilloso", "maravillosa", "increible",
})
_NEGACIONES_MENCION = ("no quiero", "no necesito", "no busco", "no solicito", "no me interesa", "ya no")


def _segmento_mencion_con_solicitud(segmento: str) -> bool:
    limpio = segmento.strip()
    if not limpio or es_trivial(limpio):
        return False
    tokens = normalizar_comentario(limpio).split()
    if not tokens or not any(c.isalpha() for c in "".join(tokens)):
        return False
    if "?" in limpio or "¿" in limpio:
        return True
    normalizado = " ".join(tokens)
    if any(normalizado == neg or normalizado.startswith(f"{neg} ") for neg in _NEGACIONES_MENCION):
        return False
    if tokens[0] == "gracias" or tokens[:2] in (["muchas", "gracias"], ["muchisimas", "gracias"], ["mil", "gracias"]):
        return False
    if tokens[0] == "que" and len(tokens) >= 2 and tokens[1] in _ELOGIOS_MENCION:
        return False
    if tokens[0] in ("felicitaciones", "felicidades", "bravo", "exitos"):
        return False
    if any(_contiene_frase(tokens, pedido) for pedido in PEDIDOS_GENERICOS):
        return True
    return tokens[0] in _INTERROGATIVOS_MENCION or any(t in _VERBOS_SOLICITUD_MENCION for t in tokens)


def _mencion_historia_con_solicitud(texto: str) -> bool:
    """Indica si una mención en historia contiene una pregunta o solicitud explícita."""
    if not texto.strip() or es_trivial(texto):
        return False
    return any(
        _segmento_mencion_con_solicitud(segmento)
        for segmento in re.split(r"(?<=[?!.])|[\n;,]+", texto)
    )


def _es_texto_ordinario(evento: EventoMeta) -> bool:
    """Verifica si el evento corresponde a texto ordinario (no postback ni confirmación estructurada)."""
    if evento.tipo_entrada not in ('', 'message'):
        return False
    texto = evento.text.strip()
    if texto == VALOR_LEGADO_CONFIRMACION or texto.startswith(PREFIJO_CONFIRMACION):
        return False
    return True


@dataclass(frozen=True)
class DecisionIntervencion:
    accion: str  # 'responder', 'ignorar', 'aclarar'
    motivo: str = ''


def evaluar_politica_intervencion(
    evento: EventoMeta,
    texto_mensaje: str,
    *,
    propia: bool | None = None,
    disparador: object | None = None,
) -> DecisionIntervencion:
    """Evalúa de forma centralizada si corresponde responder, ignorar o aclarar un evento Meta."""
    if _es_texto_ordinario(evento) and _es_respuesta_automatica(texto_mensaje):
        return DecisionIntervencion('ignorar', 'auto_reply')

    if not evento.referencia_tipo:
        return DecisionIntervencion('responder')

    if evento.referencia_tipo == 'adjunto':
        return DecisionIntervencion('responder')

    texto_ordinario = _es_texto_ordinario(evento)

    if evento.referencia_tipo == 'mencion_historia':
        if texto_ordinario and not _mencion_historia_con_solicitud(texto_mensaje):
            return DecisionIntervencion('ignorar', 'story_mention_without_request')
        return DecisionIntervencion('responder')

    if evento.referencia_tipo in ('publicacion', 'reel'):
        if propia is False and texto_ordinario and not _mencion_historia_con_solicitud(texto_mensaje):
            return DecisionIntervencion('ignorar', 'external_reference_without_request')

    if es_apertura_referencia(texto_mensaje):
        if disparador is not None:
            return DecisionIntervencion('responder')
        if not texto_mensaje.strip():
            return DecisionIntervencion('aclarar')

    return DecisionIntervencion('responder')


def _huella_saludo_generico(evento: EventoMeta) -> str | None:
    """Devuelve una huella corta si el evento es un saludo genérico de texto, sin PII."""
    if evento.tipo_entrada not in ("", "message"):
        return None
    texto = evento.text.strip()
    if not texto or texto == VALOR_LEGADO_CONFIRMACION or texto.startswith(PREFIJO_CONFIRMACION):
        return None
    if any(c.isdigit() for c in texto):
        return None
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFD", texto.casefold()) if unicodedata.category(c) != "Mn"
    )
    palabras = re.findall(r"[a-z]+", sin_acentos)
    if not palabras or len(palabras) > 8:
        return None
    if not (es_trivial(texto) and tipo_trivial(texto) == "saludo"):
        if not any(p in _ANCLAS_SALUDO for p in palabras):
            return None
        if not all(p in _ANCLAS_SALUDO or p in _CORTESIA_SALUDO for p in palabras):
            return None
    return hashlib.sha256(" ".join(palabras).encode("utf-8")).hexdigest()[:16]


def codificar(mensaje: Mensaje) -> dict:
    datos: dict = {'tipo': type(mensaje).__name__, 'texto': mensaje.texto}
    if isinstance(mensaje, MensajeTexto):
        return datos
    campo, opciones = ('elementos', mensaje.elementos) if isinstance(mensaje, MensajeLista) else (
        'opciones', mensaje.opciones,
    )
    # El lector de main solo conoce los campos de transporte de cada opción.
    datos[campo] = tuple(
        {'titulo': o.titulo, 'valor': o.valor, 'url': o.url, 'detalle': o.detalle, 'corto': o.corto}
        for o in opciones
    )
    return datos


def decodificar(datos: dict):
    tipo = _TIPOS[datos['tipo']]
    args = {k: v for k, v in datos.items() if k != 'tipo'}
    for campo in ('opciones', 'elementos'):
        if campo in args:
            args[campo] = tuple(Opcion(**o) for o in args[campo])
    return tipo(**args)


class ConsumidorMeta:
    def __init__(self, chat, store: MetaEventStore, clientes: dict, *, enviar: bool = False,
                 ahora=lambda: datetime.now(UTC), pausa: float = 0.25, procesamiento_timeout: float = 180,
                 disparadores: RepositorioDisparadores | None = None,
                 programas: ProgramasRepository | None = None,
                 sesiones: SqlSessionStore | None = None, publicaciones=None,
                 cuentas: frozenset[tuple[str, str]] | None = None, anuncios=None,
                 vigia: VigiaRechazos | None = None, silenciadas=None, pausada: bool = False):
        self.cuentas = cuentas  # (canal, id de cuenta) del runtime actual; None = sin filtro
        self.chat, self.store, self.clientes = chat, store, clientes
        self.vigia = vigia or VigiaRechazos()
        self.silenciadas = silenciadas  # Silenciadas (opcional): freno de ráfagas y de bots
        self.pausada = pausada  # freno de emergencia: no se contesta nada; se cambia en caliente desde Telegram o el panel
        self.enviar, self.ahora, self.pausa = enviar, ahora, pausa
        self._tarea = None
        self._recuperacion_pendiente = False
        self._cerrando = False
        self.procesamiento_timeout = procesamiento_timeout
        self.disparadores, self.programas = disparadores, programas
        self.sesiones = sesiones
        self.anuncios = anuncios  # ResolutorAnuncios (opcional): sin él se guarda solo el ad_id
        self.publicaciones = publicaciones  # vínculos de publicaciones con programas y eventos (opcional)
        self.resolver_programa = ResolverPrograma(BuscarProgramas(programas)) if programas is not None else None
        self.obtener_programa = ObtenerPrograma(programas, lambda: self.ahora().date()) if programas is not None else None
        self._saludos_recientes: OrderedDict[str, tuple[str, datetime, int]] = OrderedDict()

    def iniciar(self):
        if self._tarea is None:
            self._cerrando = False
            self._tarea = asyncio.create_task(self._bucle())

    def activo(self) -> bool:
        return self._tarea is not None and not self._tarea.done()

    def _vigente(self, evento) -> bool:
        diferencia = self.ahora() - evento.occurred_at
        return -timedelta(minutes=5) <= diferencia < timedelta(hours=24)

    def _es_saludo_repetido(self, evento: EventoMeta) -> bool:
        clave = hashlib.sha256(evento.conversation_id.encode("utf-8")).hexdigest()
        huella = _huella_saludo_generico(evento)
        if huella is None:
            self._saludos_recientes.pop(clave, None)
            return False

        ahora = self.ahora()
        registro = self._saludos_recientes.get(clave)
        if registro is None or registro[0] != huella or ahora - registro[1] > _VENTANA_SALUDO_REPETIDO:
            self._depurar_saludos(ahora)
            self._saludos_recientes[clave] = (huella, ahora, 1)
            self._saludos_recientes.move_to_end(clave)
            return False

        _, inicio, cantidad = registro
        cantidad += 1
        self._saludos_recientes[clave] = (huella, inicio, cantidad)
        self._saludos_recientes.move_to_end(clave)
        return cantidad > _MAX_SALUDOS_SEGUIDOS

    def _depurar_saludos(self, ahora: datetime) -> None:
        expiradas = [
            k for k, (_, inicio, _) in self._saludos_recientes.items()
            if ahora - inicio > _VENTANA_SALUDO_REPETIDO
        ]
        for k in expiradas:
            del self._saludos_recientes[k]
        while len(self._saludos_recientes) >= _MAX_CONVERSACIONES_SALUDO:
            self._saludos_recientes.popitem(last=False)

    async def paso(self) -> bool:
        if self._recuperacion_pendiente:
            await self.store.recuperar_interrumpidos()
            self._recuperacion_pendiente = False
        try:
            return await self._procesar_paso()
        except Exception:
            self._recuperacion_pendiente = True
            raise

    async def _procesar_paso(self) -> bool:
        if self.cuentas is not None:
            await self.store.descartar_ajenas(self.cuentas)
        preparado = await self.store.siguiente_preparado()
        if preparado is not None:
            if self.pausada:  # lo ya preparado tampoco sale: llegaría tarde y fuera de contexto
                await self.store.marcar(preparado.key, 'done', 'paused')
            else:
                await self._entregar(preparado)
            return True
        evento = await self.store.reclamar(self.ahora())
        if evento is None:
            return False
        if not self._vigente(evento):
            await self.store.marcar(evento.key, 'expired', 'outside_window')
            return True
        # Los frenos rigen siempre, aunque los límites de frecuencia estén apagados.
        if self.pausada:
            if self.silenciadas is not None:
                await self.silenciadas.tocar(evento)  # sigue escribiendo: que no vuelva sola al terminar la pausa
            await self.store.marcar(evento.key, 'done', 'paused')
            return True
        if self.silenciadas is not None and await self.silenciadas.revisar(
            evento, evento.text if _es_texto_ordinario(evento) else '', self.store,
        ):
            await self.store.marcar(evento.key, 'done', 'conversation_muted')
            return True
        if self._es_saludo_repetido(evento):
            await self.store.marcar(evento.key, 'done', 'repeated_greeting')
            return True
        async def preparar(respuesta: Respuesta, sesion: Sesion | None) -> None:
            if not respuesta.texto:
                # Rechazo repetido por límite de frecuencia: el aviso ya salió una vez, no se contesta.
                await self.store.marcar(evento.key, 'done', 'rate_limited')
                return
            respuesta = atribuir_respuesta(respuesta, evento.channel)
            mensajes = presentador_de(evento.channel).presentar(respuesta)
            # La plantilla genérica Graph no tiene texto introductorio propio.
            partes = []
            for mensaje in mensajes:
                if isinstance(mensaje, MensajeLista) and mensaje.texto:
                    partes.append(MensajeTexto(mensaje.texto))
                    mensaje = MensajeLista('', mensaje.elementos)
                partes.append(mensaje)

            async def guardar_sesion(conn) -> None:
                assert self.sesiones is not None and sesion is not None
                await self.sesiones.guardar_en(conn, evento.conversation_id, sesion)

            await self.store.preparar(
                evento.key, [codificar(m) for m in partes],
                guardar_sesion=guardar_sesion if sesion is not None else None,
            )

        try:
            anuncio = await self._anuncio(evento)
            with contexto_origen(evento.channel), contexto_anuncio(anuncio):
                async with asyncio.timeout(self.procesamiento_timeout):
                    await self._responder(evento, preparar)
        except Exception as exc:
            log.warning('Procesamiento Meta requiere revisión (%s)', type(exc).__name__)
            await self.store.marcar(evento.key, 'review', 'processing_failed')
        return True

    async def _anuncio(self, evento: EventoMeta) -> dict[str, str] | None:
        """Anuncio de pago de la conversación, para atribuir la consulta. Mejor esfuerzo: nunca frena la respuesta."""
        try:
            ad_id = evento.referencia_id
            if (evento.referencia_tipo == 'anuncio' and ad_id.isdigit()
                    and ad_id != evento.referencia_post_id):
                anuncio = await self.anuncios.resolver(ad_id) if self.anuncios is not None else AnuncioMeta(ad_id)
                await self.store.guardar_anuncio(evento.conversation_id, anuncio)
            else:
                anuncio = await self.store.anuncio_de(evento.conversation_id)
        except Exception as exc:
            log.warning('No se pudo atribuir el anuncio (%s)', type(exc).__name__)
            return None
        if anuncio is None:
            return None
        return {'adId': anuncio.ad_id, 'ad': anuncio.anuncio, 'adSet': anuncio.conjunto, 'campaign': anuncio.campana}

    async def _responder(self, evento: EventoMeta, preparar: PrepararRespuesta) -> None:
        texto = evento.text
        if texto == VALOR_LEGADO_CONFIRMACION and evento.tipo_entrada != "message":
            # La cola anterior guardaba el mismo texto para una pulsación y para una frase escrita.
            texto = f"{PREFIJO_CONFIRMACION}vencida"
        mensaje = IncomingMessage(evento.conversation_id, evento.user_id, texto)

        decision_inicial = evaluar_politica_intervencion(evento, mensaje.text)
        if decision_inicial.accion == 'ignorar':
            await self.store.marcar(evento.key, 'done', decision_inicial.motivo)
            return

        if not evento.referencia_tipo:
            await self.chat.responder(mensaje, preparar=preparar)
            return

        if evento.referencia_tipo == 'adjunto':
            if await self.chat.adjunto_sin_texto(mensaje, preparar=preparar) is None:
                await self.store.marcar(evento.key, 'done', 'attachment_repeated')
            return

        disparador, propia = await self._resolver_referencia(evento)
        decision = evaluar_politica_intervencion(
            evento, mensaje.text, propia=propia, disparador=disparador,
        )
        if decision.accion == 'ignorar':
            await self.store.marcar(evento.key, 'done', decision.motivo)
            return

        parametros = disparador.parametros if disparador else {}
        programa = parametros.get('programa', '')
        titulo = ' '.join(enmascarar_datos_personales(programa or evento.referencia_titulo).split())[:500]
        origen = vistas.origen_referencia(evento.referencia_tipo, titulo)

        if decision.accion == 'aclarar':
            apertura = replace(mensaje, text=vistas.origen_referencia(evento.referencia_tipo, programa))
            respuesta = Respuesta(vistas.TEXTO_REFERENCIA_ACLARAR, vistas.MENU_INICIAL)
            await self.chat.registrar_apertura(apertura, respuesta, preparar=preparar)
            return

        if es_apertura_referencia(mensaje.text):
            apertura = replace(mensaje, text=vistas.origen_referencia(evento.referencia_tipo, programa))
            if disparador:
                await self.chat.abrir(apertura, disparador.respuesta, parametros, preparar=preparar)
                return

        foco = await self._foco(programa, parametros.get('tipo', 'cualquiera'))
        await self.chat.responder(replace(mensaje, foco=foco, origen=origen), preparar=preparar)

    async def _resolver_referencia(self, evento: EventoMeta) -> tuple[object | None, bool]:
        """Devuelve `(disparador, propia)` donde `propia` indica si la referencia pertenece o está vinculada."""
        disparadores = await self.disparadores.activos() if self.disparadores is not None else []

        async def clasificar(titulo: str) -> list[str]:
            if not titulo or self.programas is None:
                return []
            return [p.nombre for p in clasificar_publicacion(titulo, await self.programas.listar())]

        async def etiquetas(media_id: str):
            """Lo vinculado a esa publicación o reel (con id numérico); de paso, se pregunta por ella si era nueva."""
            if self.publicaciones is None or evento.referencia_tipo not in ('publicacion', 'reel'):
                return Vinculos()
            await self.publicaciones.registrar_interaccion(media_id, verificar=True)
            return await self.publicaciones.vinculos(media_id)

        decision = await resolver_publicacion(
            evento.text, evento.referencia_id, disparadores, None, desde_mensaje=True,
            ids_alternativos=(evento.referencia_post_id, evento.referencia_ref, evento.referencia_codigo),
            por_titulo=(lambda: clasificar(evento.referencia_titulo)) if evento.referencia_id else None,
            por_etiquetas=lambda: etiquetas(evento.referencia_id),
        )
        if decision.disparador or (decision.accion == 'aclarar' and not decision.pedido_generico):
            return decision.disparador, True

        media_id = evento.referencia_post_id if evento.referencia_tipo == 'anuncio' else evento.referencia_id
        cliente = self.clientes.get(evento.channel)
        if media_id and cliente is not None:
            publicacion = await cliente.obtener_publicacion(media_id)
        elif evento.referencia_codigo and (instagram := self.clientes.get('instagram')) is not None:
            publicacion = await instagram.obtener_publicacion(evento.referencia_codigo, por_codigo=True)
        else:
            publicacion = None
        if publicacion is not None:
            decision = await resolver_publicacion(
                evento.text, publicacion.id, disparadores, None, desde_mensaje=True,
                ids_alternativos=(codigo_de_publicacion(publicacion.permalink, solo_enlace=True),),
                por_titulo=lambda: clasificar(publicacion.titulo),
                por_etiquetas=lambda: etiquetas(publicacion.id),
            )
            return decision.disparador, True
        return decision.disparador, bool(evento.referencia_id or evento.referencia_post_id or evento.referencia_ref)

    async def _foco(self, programa: str, tipo: str) -> Foco | None:
        if not programa or self.resolver_programa is None or self.obtener_programa is None:
            return None
        try:
            resolucion = await self.resolver_programa.ejecutar(programa, a_tipo(tipo), aproximar=False)
            if resolucion.estado == 'unico':
                elegido = resolucion.programas[0]
                ficha = await self.obtener_programa.ejecutar(elegido.categoria, elegido.id)
                return ficha.foco if ficha is not None else None
        except FuenteNoDisponible:
            return None
        return None

    async def _entregar(self, evento):
        for parte in await self.store.partes(evento.key):
            if parte['status'] != 'pending':
                continue
            if not self._vigente(evento):
                await self.store.marcar(evento.key, 'expired', 'outside_window')
                return
            if not await self.store.reservar_parte(evento.key, parte['parte']):
                continue
            if not self.enviar:
                await self.store.resultado_parte(evento.key, parte['parte'], 'simulada')
                continue
            try:
                cliente = self.clientes[evento.channel]
                resultado = await cliente.enviar(evento.user_id, decodificar(parte['mensaje']))
            except Exception as exc:
                # Una excepción local después de reservar no prueba que Meta no recibió el envío.
                log.warning('Falló el envío de un mensaje (%s)', type(exc).__name__)
                await self.store.resultado_parte(evento.key, parte['parte'], 'incierta')
                return
            await self.store.resultado_parte(
                evento.key, parte['parte'], resultado.estado, resultado.message_id,
            )
            await self.vigia.registrar(evento.channel, 'un mensaje directo', resultado)
            if resultado.estado != 'enviada':
                return
            if self.silenciadas is not None:
                self.silenciadas.registrar_envio(evento.conversation_id, parte['mensaje'].get('texto', ''), self.ahora())

    async def _bucle(self):
        while not self._cerrando:
            try:
                hubo_trabajo = await self.paso()
            except Exception as exc:
                log.warning('Consumidor Meta detenido temporalmente (%s)', type(exc).__name__)
                hubo_trabajo = False
            if not hubo_trabajo:
                await asyncio.sleep(self.pausa)

    async def close(self, espera: float = 10):
        """Deja terminar el paso en curso hasta `espera` s; si no termina lo cancela y, al reiniciar, queda en revisión."""
        if self._tarea is not None:
            self._cerrando = True
            hechas, _ = await asyncio.wait({self._tarea}, timeout=espera)
            if not hechas:
                self._tarea.cancel()
                await asyncio.wait({self._tarea})
            self._tarea = None
