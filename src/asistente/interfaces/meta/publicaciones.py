"""Vincula cada publicación de Instagram con programas, seminarios y eventos, preguntando por Telegram.

Una publicación nueva llega de tres maneras: el barrido diario, el pedido manual (/publicaciones) o una
persona que comenta o escribe sobre ella. En los tres casos se guarda como «pendiente» y el aviso lo manda quien
logre reclamarla; una persona confirma la sugerencia o la descarta. El asistente nunca
vincula por su cuenta: solo sugiere.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from asistente.application.clasificacion_publicaciones import clasificar_publicacion
from asistente.application.comentarios import Vinculos
from asistente.domain.busqueda import contiene_titulo, palabras_clave, puntaje_clave
from asistente.domain.programas import Categoria
from asistente.infrastructure.meta.publicaciones import MAX_EPIGRAFE, TIPOS, PublicacionStore
from asistente.interfaces.meta.moderacion import Resultado

log = logging.getLogger(__name__)

PREFIJO = "p"
# shortcut: hora, antigüedad y tope fijos en el código; pasarlos a configuración si hace falta moverlos.
HORA = time(9, 0)
ANTIGUEDAD = timedelta(days=30)
MAX_AVISOS = 10
PAUSA_AVISOS = 1.5  # Telegram admite unos 20 mensajes por minuto en un grupo
_UMBRAL_EVENTO = 0.75
SIN_AVISO = "Ese aviso ya no sirve. Usá /pendientes."
SIN_ELEGIR = "Primero elegí a qué corresponde."
REEMPLAZADO = "Ese aviso fue reemplazado por uno más nuevo."
# Instagram: media id numérico; Facebook: «{página}_{publicación}». Con 40 caracteres «p:c:<id>:<intento>»
# (intento de hasta 9) cabe de sobra en los 64 bytes de callback_data.
_ID = re.compile(r"(?=.{1,40}$)[0-9]+(?:_[0-9]+)?")


@dataclass(frozen=True)
class Sugerencia:
    programas: tuple[int, ...] = ()
    seminarios: tuple[int, ...] = ()
    eventos: tuple[int, ...] = ()
    nombres: tuple[str, ...] = ()

    def como_dict(self) -> dict[str, list[int]]:
        return {t: list(getattr(self, t)) for t in TIPOS}


def es_media_id(valor: str) -> bool:
    return bool(_ID.fullmatch(valor or ""))


def sugerido_de(fila: dict) -> dict[str, list[int]]:
    return {t: list(fila[f"sugerido_{t}"]) for t in TIPOS}


def es_de_otro_aviso(fila: dict, intento: int | None, mensaje_id: int | None) -> bool:
    """El botón no es del aviso vigente. Con «avisando» todavía no se guardó el mensaje nuevo: alcanza el intento."""
    return fila["intento"] != intento or bool(
        mensaje_id and fila["estado"] == "preguntada" and fila["mensaje_id"] != mensaje_id)


class _AvisoRechazado(Exception):
    """Telegram rechazó el aviso; el mensaje es su código controlado (p. ej. http_400)."""


def segundos_hasta_la_proxima_corrida(ahora: datetime, zona: ZoneInfo) -> float:
    local = ahora.astimezone(zona)
    objetivo = datetime.combine(local.date(), HORA, zona)
    if objetivo <= local:
        objetivo = datetime.combine(local.date() + timedelta(days=1), HORA, zona)
    return (objetivo - ahora).total_seconds()  # aware de distinta zona: resta real, también con horario de verano


def _fecha(texto: str) -> datetime | None:
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError:
        return None
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=UTC)


def _coincide_evento(epigrafe: str, titulo: str) -> bool:
    return contiene_titulo(epigrafe, titulo) or (
        len(palabras_clave(titulo)) >= 2 and puntaje_clave(titulo, epigrafe) >= _UMBRAL_EVENTO
    )


@dataclass
class Publicaciones:
    store: PublicacionStore
    telegram: object  # TelegramClient: enviar, enviar_con_botones, editar
    instagram: object  # MetaClient: listar_publicaciones, obtener_publicacion
    catalogo: object  # ProgramasRepository
    eventos: object  # EventosRepository
    zona: ZoneInfo = field(default_factory=lambda: ZoneInfo("America/Montevideo"))
    ahora: Callable[[], datetime] = lambda: datetime.now(UTC)
    dormir: Callable[[float], Awaitable] = asyncio.sleep
    ultimo_error: str = ""  # el último fallo de Graph o Telegram, para mostrarlo en el panel
    facebook: object | None = None  # MetaClient de la Página: obtener_publicacion de ids «página_publicación»
    anuncios: object | None = None  # ResolutorAnuncios con cuenta publicitaria: listar_publicaciones de los anuncios activos
    candado: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)  # elegir, confirmar y corregir, de a uno
    _en_curso: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)
    _tareas: set = field(default_factory=set, init=False)
    _diaria: asyncio.Task | None = field(default=None, init=False)

    # --- Ciclo de vida -------------------------------------------------------------------------------

    async def iniciar(self) -> None:
        await self.store.inicializar()
        await self.store.recuperar_interrumpidos()
        self._diaria = asyncio.create_task(self._bucle())

    async def _bucle(self) -> None:
        while True:
            await self.dormir(segundos_hasta_la_proxima_corrida(self.ahora(), self.zona))
            try:
                await self.buscar_nuevas()
            except Exception as exc:
                log.warning("Falló el barrido diario de publicaciones (%s)", type(exc).__name__)

    def lanzar(self, trabajo: Awaitable) -> None:
        """Corre `trabajo` en segundo plano sin que nadie espere (el webhook responde al instante)."""
        tarea = asyncio.ensure_future(trabajo)
        self._tareas.add(tarea)
        tarea.add_done_callback(self._tareas.discard)

    async def close(self) -> None:
        for tarea in (self._diaria, *self._tareas):
            if tarea is not None and not tarea.done():
                tarea.cancel()
        await asyncio.gather(*(t for t in (self._diaria, *self._tareas) if t is not None), return_exceptions=True)
        self._diaria = None
        await self.store.close()

    # --- Detección -----------------------------------------------------------------------------------

    def _cliente(self, publicacion_id: str):
        return self.facebook if "_" in publicacion_id and self.facebook is not None else self.instagram

    @property
    def ocupado(self) -> bool:
        return self._en_curso.locked()

    async def buscar_nuevas(self) -> tuple[int, str]:
        """(avisos enviados, error). Las viejas o sin fecha pasan a «sin vínculo» sin preguntar."""
        async with self._en_curso:
            # (nombre, listar, aplica la antigüedad). Un anuncio activo sigue vigente aunque se haya creado hace meses.
            fuentes = [("Instagram", self.instagram.listar_publicaciones, True)]
            if self.anuncios is not None:
                fuentes.append(("Anuncios", self.anuncios.listar_publicaciones, False))
            errores: list[tuple[str, str]] = []
            corte = self.ahora() - ANTIGUEDAD
            for nombre, listar, con_corte in fuentes:
                try:
                    lista, error = await listar()
                except Exception as exc:
                    lista, error = [], type(exc).__name__
                if error:
                    errores.append((nombre, error))
                    continue
                for p in lista:
                    if not es_media_id(p.id):
                        continue
                    fecha = _fecha(p.fecha)
                    viejo = con_corte and (fecha is None or fecha < corte)
                    await self.store.insertar(p.id, p.permalink, " ".join(p.titulo.split()), fecha,
                                              "sin_vinculo" if viejo else "pendiente")
            de_fuentes = "; ".join(f"{n} ({e})" for n, e in errores)
            self.ultimo_error = de_fuentes
            # Si una fuente falla, lo que trajo la otra se avisa igual; solo sin ninguna se devuelve el error.
            if len(errores) == len(fuentes):
                return 0, errores[0][1]
            enviados = await self._avisar_pendientes()
            # Un aviso que salió bien limpia `ultimo_error`; el fallo de una fuente tiene que seguir a la vista.
            self.ultimo_error = "; ".join(dict.fromkeys(e for e in (de_fuentes, self.ultimo_error) if e))
            return enviados, ""

    async def _avisar_pendientes(self) -> int:
        # Las más recientes primero; el resto queda pendiente para la próxima corrida.
        pendientes = sorted(await self.store.listar("pendiente"),
                            key=lambda f: f["fecha"].timestamp() if f["fecha"] else 0, reverse=True)
        enviados = 0
        for fila in pendientes[:MAX_AVISOS]:
            if enviados:
                await self.dormir(PAUSA_AVISOS)
            enviados += await self.avisar(fila["publicacion_id"])
        return enviados

    async def registrar_interaccion(self, publicacion_id: str, verificar: bool = False) -> None:
        """Alguien comentó o escribió sobre esta publicación: si no la conocíamos, se pregunta por ella.

        `verificar`: en un DM se puede compartir una publicación ajena; solo se registra si Graph la reconoce
        como de la cuenta (si no, cualquiera podría llenar el chat de Telegram de avisos)."""
        if not es_media_id(publicacion_id):
            return
        if verificar and await self.store.obtener(publicacion_id) is None:
            publicacion = await self._cliente(publicacion_id).obtener_publicacion(publicacion_id)
            if publicacion is None:
                return
            await self.store.insertar(publicacion_id, publicacion.permalink, " ".join(publicacion.titulo.split()))
        await self.store.insertar(publicacion_id)
        fila = await self.store.obtener(publicacion_id)
        if fila and fila["estado"] == "pendiente":
            self.lanzar(self.avisar(publicacion_id))

    # --- Aviso ---------------------------------------------------------------------------------------

    async def sugerir(self, epigrafe: str) -> Sugerencia:
        """Posgrados y seminarios por título o sigla; eventos por título o por casi todas sus palabras clave."""
        if not epigrafe:
            return Sugerencia()
        programas: list = []
        eventos: list = []
        try:
            programas = clasificar_publicacion(epigrafe, await self.catalogo.listar())
        except Exception as exc:
            log.warning("Sin catálogo para sugerir vínculos (%s)", type(exc).__name__)
        try:
            proximos = await self.eventos.listar(texto=None, desde=self.ahora(), limite=50)
            eventos = [e for e in proximos if _coincide_evento(epigrafe, e.titulo)]
        except Exception as exc:
            log.warning("Sin eventos para sugerir vínculos (%s)", type(exc).__name__)
        return Sugerencia(
            tuple(p.id for p in programas if p.categoria is Categoria.OFERTA),
            tuple(p.id for p in programas if p.categoria is Categoria.SEMINARIO),
            tuple(e.id for e in eventos),
            (*(p.nombre for p in programas), *(f"{e.titulo} (evento)" for e in eventos)),
        )

    def botones(self, publicacion_id: str, intento: int, hay_sugerencia: bool) -> list[list[tuple[str, str]]]:
        confirmar = [[("✅ Confirmar", f"{PREFIJO}:c:{publicacion_id}:{intento}")]] if hay_sugerencia else []
        return [*confirmar, [("🔎 Elegir", f"{PREFIJO}:e:{publicacion_id}:{intento}"),
                             ("∅ Sin vínculo", f"{PREFIJO}:n:{publicacion_id}:{intento}")]]

    async def fila_siguiente(self, publicacion_id: str) -> list[list[tuple[str, str]]]:
        """Botón para seguir con la próxima publicación, si después de esta queda alguna."""
        if await self.store.siguiente_por_decidir(publicacion_id) is None:
            return []
        return [[("⏭ Siguiente publicación", f"{PREFIJO}:s:{publicacion_id}")]]

    async def enviar_siguiente(self, despues_de: str = "") -> str:
        """Vuelve a mandar el próximo aviso pendiente y cierra el anterior. Devuelve qué decir a quien lo pidió."""
        async with self.candado:
            fila = await self.store.siguiente_por_decidir(despues_de)
            if fila is None:
                return "No quedan más publicaciones pendientes."
            return await self._reenviar(fila)

    async def _reenviar(self, fila: dict) -> str:
        await self.store.reponer(fila["publicacion_id"])
        if not await self.avisar(fila["publicacion_id"], con_siguiente=True):
            return "No pude mandar esa publicación. Probá de nuevo con /pendientes."
        if fila["mensaje_id"]:
            await self._cerrar_aviso(fila, f"⚠️ {REEMPLAZADO}", fila["mensaje_id"], con_botones=False)
        return ""

    async def abrir(self, publicacion_id: str) -> str:
        """Manda la publicación a Telegram para vincularla. Una ya resuelta se muestra como está, sin reabrirla."""
        async with self.candado:
            fila = await self.store.obtener(publicacion_id)
            if fila is None:
                return "No encontré esa publicación."
            if fila["estado"] not in ("etiquetada", "sin_vinculo"):
                return await self._reenviar(fila)
            texto = self._texto_resuelta(fila, await self._linea_resuelta(fila))
            mensaje_id, motivo = await self.telegram.enviar_con_botones(texto, [[self._boton_corregir(fila)]])
            return "" if mensaje_id is not None else f"Telegram no aceptó el mensaje ({motivo})."

    async def abrir_enlace(self, codigo: str) -> str:
        """Abre la publicación de un enlace de Instagram; si no estaba guardada, la busca entre las de la cuenta."""
        fila = await self.store.por_codigo(codigo)
        if fila:
            return await self.abrir(fila["publicacion_id"])
        publicacion = await self.instagram.obtener_publicacion(codigo, por_codigo=True)
        if publicacion is None or not es_media_id(publicacion.id):
            return "No encontré esa publicación entre las últimas de la cuenta de Instagram."
        await self.store.insertar(publicacion.id, publicacion.permalink, " ".join(publicacion.titulo.split()),
                                  _fecha(publicacion.fecha))
        return await self.abrir(publicacion.id)

    async def avisar(self, publicacion_id: str, con_siguiente: bool = False) -> bool:
        """Manda el aviso si logra reclamar la publicación. Si algo falla, vuelve a «pendiente»."""
        if not await self.store.reclamar(publicacion_id):
            return False
        try:
            fila = await self.store.obtener(publicacion_id)
            epigrafe, enlace, intento = fila["epigrafe"], fila["enlace"], fila["intento"]
            # Lo guardado se corta en MAX_EPIGRAFE: el nombre del programa puede estar más adelante.
            if len(epigrafe) < MAX_EPIGRAFE and epigrafe and enlace:
                completo = epigrafe
            else:
                publicacion = await self._cliente(publicacion_id).obtener_publicacion(publicacion_id)
                completo = (" ".join(publicacion.titulo.split()) if publicacion else "") or epigrafe
                epigrafe = epigrafe or completo
                enlace = enlace or (publicacion.permalink if publicacion else "")
            sugerido = sugerido_de(fila)
            if any(sugerido.values()):  # ya había algo elegido o sugerido: volver a avisar no lo pierde
                nombres = await self.nombres(sugerido)
            else:
                sugerencia = await self.sugerir(completo)
                sugerido, nombres = sugerencia.como_dict(), " · ".join(sugerencia.nombres)
            await self.store.sugerir(publicacion_id, sugerido, enlace, epigrafe)
            texto = self.texto_aviso(epigrafe, enlace, nombres, "📌 Publicación pendiente" if con_siguiente else "📌 Publicación nueva")
            botones = self.botones(publicacion_id, intento, bool(nombres))
            if con_siguiente:
                botones += await self.fila_siguiente(publicacion_id)
            mensaje_id, motivo = await self.telegram.enviar_con_botones(texto, botones)
            if mensaje_id is None:
                raise _AvisoRechazado(motivo)
        except Exception as exc:
            detalle = str(exc) if isinstance(exc, _AvisoRechazado) else type(exc).__name__  # nunca texto libre de la excepción
            self.ultimo_error = f"No se pudo avisar de una publicación ({detalle})"
            log.warning("No se pudo avisar de una publicación (%s)", type(exc).__name__)
            await self.store.devolver(publicacion_id)
            return False
        self.ultimo_error = ""
        await self.store.avisada(publicacion_id, mensaje_id)
        fila = await self.store.obtener(publicacion_id)
        if fila["estado"] != "preguntada":
            # Se resolvió en el panel mientras se enviaba: el aviso no debe quedar con botones.
            await self._cerrar_aviso(fila, await self._linea_resuelta(fila), mensaje_id)
        return True

    # --- Decisiones (Telegram y panel) ---------------------------------------------------------------

    def texto_aviso(self, epigrafe: str, enlace: str, nombres: str, titulo: str = "📌 Publicación") -> str:
        return (f"{titulo}\n«{epigrafe[:MAX_EPIGRAFE] or 'sin epígrafe'}»\n{enlace}\n\n"
                f"Sugerido: {nombres or 'ningún programa, seminario ni evento'}")

    async def nombres(self, fila: dict) -> str:
        """Títulos de lo vinculado; si el sitio no responde, los ids."""
        try:
            catalogo = await self.catalogo.listar()
        except Exception:
            catalogo = []
        try:
            proximos = await self.eventos.listar(texto=None, desde=self.ahora(), limite=100)
        except Exception:
            proximos = []
        claves = [(Categoria.OFERTA, i) for i in fila["programas"]] + [(Categoria.SEMINARIO, i) for i in fila["seminarios"]]
        nombres = [next((p.nombre for p in catalogo if (p.categoria, p.id) == c), f"#{c[1]}") for c in claves]
        nombres += [next((f"{e.titulo} (evento)" for e in proximos if e.id == i), f"evento #{i}") for i in fila["eventos"]]
        return " · ".join(nombres)

    @staticmethod
    def _texto_resuelta(fila: dict, linea: str) -> str:
        return f"📌 «{fila['epigrafe'][:200] or 'sin epígrafe'}»\n{fila['enlace']}\n\n{linea}"

    @staticmethod
    def _boton_corregir(fila: dict) -> tuple[str, str]:
        rotulo = "🔎 Vincular" if fila["estado"] == "sin_vinculo" else "✏️ Corregir"
        return rotulo, f"{PREFIJO}:r:{fila['publicacion_id']}:{fila['intento']}"

    async def _cerrar_aviso(self, fila: dict, linea: str, mensaje_id: int | None = None, con_botones: bool = True) -> None:
        mensaje_id = mensaje_id or fila["mensaje_id"]
        if not mensaje_id:
            return
        botones = None
        if con_botones:
            botones = [[self._boton_corregir(fila)], *await self.fila_siguiente(fila["publicacion_id"])]
        ok, motivo = await self.telegram.editar(mensaje_id, self._texto_resuelta(fila, linea), botones)
        if not ok:
            log.warning("No se pudo actualizar el aviso de la publicación (%s)", motivo)

    async def _linea_resuelta(self, fila: dict) -> str:
        quien = fila["actualizado_por"]
        if not quien:
            return "∅ Sin vínculo: era vieja cuando se encontró y no se preguntó por ella."
        nombres = await self.nombres(fila) if fila["estado"] == "etiquetada" else ""
        return f"✅ Vinculada por {quien}: {nombres}" if nombres else f"∅ Sin vínculo, marcada por {quien}."

    async def _decidir(self, aplicar, publicacion_id: str, quien: str, intento: int | None, mensaje_id: int | None,
                       linea: Callable[[dict], Awaitable[str]], hecho: str) -> Resultado:
        fila = await self.store.obtener(publicacion_id)
        vigente = fila is not None and not es_de_otro_aviso(fila, intento, mensaje_id)
        if vigente and await aplicar(publicacion_id, quien, intento):
            fila = await self.store.obtener(publicacion_id)
            await self._cerrar_aviso(fila, await linea(fila), mensaje_id)
            return Resultado(True, hecho)
        fila = await self.store.obtener(publicacion_id)
        if fila and fila["estado"] in ("preguntada", "avisando"):
            # Sigue abierta: el botón es de un aviso anterior. Ese mensaje se cierra, si sabemos cuál es.
            if mensaje_id and mensaje_id != fila["mensaje_id"]:
                await self._cerrar_aviso(fila, f"⚠️ {REEMPLAZADO}", mensaje_id, con_botones=False)
            return Resultado(False, REEMPLAZADO)
        if fila and fila["estado"] == "pendiente":
            return Resultado(False, SIN_AVISO)
        return Resultado(False, "Esa publicación ya fue resuelta o no existe.")

    async def confirmar(self, publicacion_id: str, quien: str, intento: int | None,
                        mensaje_id: int | None = None) -> Resultado:
        async def linea(fila):
            return f"✅ Vinculada por {quien}: {await self.nombres(fila)}"

        async with self.candado:
            fila = await self.store.obtener(publicacion_id)
            if (fila and fila["estado"] in ("preguntada", "avisando") and not es_de_otro_aviso(fila, intento, mensaje_id)
                    and not any(sugerido_de(fila).values())):
                return Resultado(False, SIN_ELEGIR)
            return await self._decidir(self.store.confirmar, publicacion_id, quien, intento, mensaje_id, linea, "Vinculada.")

    async def descartar(self, publicacion_id: str, quien: str, intento: int | None,
                        mensaje_id: int | None = None) -> Resultado:
        async def linea(fila):
            return f"∅ Sin vínculo, marcada por {quien}."

        async with self.candado:
            return await self._decidir(self.store.descartar, publicacion_id, quien, intento, mensaje_id, linea,
                                       "Marcada sin vínculo.")

    # --- Uso de las etiquetas ------------------------------------------------------------------------

    async def vinculos(self, publicacion_id: str) -> Vinculos:
        """Lo vinculado a la publicación, para que una respuesta lo use. Vacío si no está etiquetada."""
        fila = await self.store.obtener(publicacion_id) if es_media_id(publicacion_id) else None
        if fila is None or fila["estado"] != "etiquetada":
            return Vinculos()
        catalogo = await self.catalogo.listar() if fila["programas"] or fila["seminarios"] else []
        claves = [(Categoria.OFERTA, i) for i in fila["programas"]] + [(Categoria.SEMINARIO, i) for i in fila["seminarios"]]
        nombres = tuple(p.nombre for clave in claves for p in catalogo if (p.categoria, p.id) == clave)
        eventos = tuple(fila["eventos"])
        if eventos:
            # Los eventos ya realizados no cuentan: sin vigentes, la respuesta sigue por el epígrafe o la IA.
            try:
                ahora = self.ahora()
                vigentes = {e.id for e in await self.eventos.listar(texto=None, desde=ahora, limite=100)
                            if e.inicio is not None and e.inicio >= ahora}
            except Exception:
                vigentes = set(eventos)
            eventos = tuple(i for i in eventos if i in vigentes)
        return Vinculos(nombres, eventos)
