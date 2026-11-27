"""Vincula cada publicación de Instagram con programas, seminarios y eventos, preguntando por Telegram.

Una publicación nueva llega de tres maneras: el barrido diario, el pedido manual (panel o /publicaciones) o una
persona que comenta o escribe sobre ella. En los tres casos se guarda como «pendiente» y el aviso lo manda quien
logre reclamarla; una persona confirma la sugerencia, la descarta o la edita en el panel. El asistente nunca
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
from asistente.infrastructure.meta.publicaciones import TIPOS, PublicacionStore
from asistente.interfaces.meta.moderacion import Resultado

log = logging.getLogger(__name__)

PREFIJO = "p"
# shortcut: hora, antigüedad y tope fijos en el código; pasarlos a configuración si hace falta moverlos.
HORA = time(9, 0)
ANTIGUEDAD = timedelta(days=30)
MAX_AVISOS = 10
PAUSA_AVISOS = 1.5  # Telegram admite unos 20 mensajes por minuto en un grupo
_UMBRAL_EVENTO = 0.75
REEMPLAZADO = "Ese aviso fue reemplazado por uno más nuevo."
_ID = re.compile(r"[0-9]{1,40}")  # con 40 dígitos «p:c:<id>:<intento>» (intento de hasta 9) cabe de sobra en los 64 bytes de callback_data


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
    base_url: str = ""
    ahora: Callable[[], datetime] = lambda: datetime.now(UTC)
    dormir: Callable[[float], Awaitable] = asyncio.sleep
    ultimo_error: str = ""  # el último fallo de Graph o Telegram, para mostrarlo en el panel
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

    @property
    def ocupado(self) -> bool:
        return self._en_curso.locked()

    async def buscar_nuevas(self) -> tuple[int, str]:
        """(avisos enviados, error). Las viejas o sin fecha pasan a «sin vínculo» sin preguntar."""
        async with self._en_curso:
            try:
                lista, error = await self.instagram.listar_publicaciones()
            except Exception as exc:
                lista, error = [], type(exc).__name__
            self.ultimo_error = f"Instagram ({error})" if error else ""
            if error:
                return 0, error
            corte = self.ahora() - ANTIGUEDAD
            for p in lista:
                if not es_media_id(p.id):
                    continue
                fecha = _fecha(p.fecha)
                viejo = fecha is None or fecha < corte
                await self.store.insertar(p.id, p.permalink, " ".join(p.titulo.split()), fecha,
                                          "sin_vinculo" if viejo else "pendiente")
            return await self._avisar_pendientes(), ""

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
            publicacion = await self.instagram.obtener_publicacion(publicacion_id)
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

    def _botones(self, publicacion_id: str, intento: int, hay_sugerencia: bool) -> list[list[tuple[str, str]]]:
        fila = [("✅ Confirmar sugerencia", f"{PREFIJO}:c:{publicacion_id}:{intento}")] if hay_sugerencia else []
        fila.append(("∅ Sin vínculo", f"{PREFIJO}:n:{publicacion_id}:{intento}"))
        if self.base_url.strip().lower().startswith("https://"):
            fila.append(("✏️ Editar en el panel", f"{self.base_url.rstrip('/')}/admin/publicaciones/{publicacion_id}"))
        return [fila]

    async def avisar(self, publicacion_id: str) -> bool:
        """Manda el aviso si logra reclamar la publicación. Si algo falla, vuelve a «pendiente»."""
        if not await self.store.reclamar(publicacion_id):
            return False
        try:
            fila = await self.store.obtener(publicacion_id)
            epigrafe, enlace, intento = fila["epigrafe"], fila["enlace"], fila["intento"]
            if not epigrafe or not enlace:
                publicacion = await self.instagram.obtener_publicacion(publicacion_id)
                if publicacion is not None:
                    epigrafe = epigrafe or " ".join(publicacion.titulo.split())
                    enlace = enlace or publicacion.permalink
            sugerencia = await self.sugerir(epigrafe)
            await self.store.sugerir(publicacion_id, sugerencia.como_dict(), enlace, epigrafe)
            sugerido = " · ".join(sugerencia.nombres) or "ningún programa, seminario ni evento (elija en el panel)"
            texto = (f"📌 Publicación nueva\n«{epigrafe[:300] or 'sin epígrafe'}»\n{enlace}\n\nSugerido: {sugerido}")
            mensaje_id, motivo = await self.telegram.enviar_con_botones(
                texto, self._botones(publicacion_id, intento, bool(sugerencia.nombres)))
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

    async def _nombres(self, fila: dict) -> str:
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

    async def _cerrar_aviso(self, fila: dict, linea: str, mensaje_id: int | None = None) -> None:
        mensaje_id = mensaje_id or fila["mensaje_id"]
        if not mensaje_id:
            return
        texto = f"📌 «{fila['epigrafe'][:200] or 'sin epígrafe'}»\n{fila['enlace']}\n\n{linea}"
        ok, motivo = await self.telegram.editar(mensaje_id, texto, None)
        if not ok:
            log.warning("No se pudo actualizar el aviso de la publicación (%s)", motivo)

    async def _linea_resuelta(self, fila: dict) -> str:
        quien = fila["actualizado_por"]
        nombres = await self._nombres(fila) if fila["estado"] == "etiquetada" else ""
        return f"✅ Vinculada por {quien}: {nombres}" if nombres else f"∅ Sin vínculo, marcada por {quien}."

    async def _decidir(self, aplicar, publicacion_id: str, quien: str, intento: int | None, mensaje_id: int | None,
                       linea: Callable[[dict], Awaitable[str]], hecho: str) -> Resultado:
        if await aplicar(publicacion_id, quien, intento):
            fila = await self.store.obtener(publicacion_id)
            await self._cerrar_aviso(fila, await linea(fila), mensaje_id)
            return Resultado(True, hecho)
        fila = await self.store.obtener(publicacion_id)
        if fila and fila["estado"] in ("preguntada", "avisando"):
            # Sigue abierta: el botón es de un aviso anterior. Ese mensaje se cierra, si sabemos cuál es.
            if mensaje_id and mensaje_id != fila["mensaje_id"]:
                await self._cerrar_aviso(fila, f"⚠️ {REEMPLAZADO}", mensaje_id)
            return Resultado(False, REEMPLAZADO)
        return Resultado(False, "Esa publicación ya fue resuelta o no existe.")

    async def confirmar(self, publicacion_id: str, quien: str, intento: int | None,
                        mensaje_id: int | None = None) -> Resultado:
        async def linea(fila):
            return f"✅ Vinculada por {quien}: {await self._nombres(fila)}"

        return await self._decidir(self.store.confirmar, publicacion_id, quien, intento, mensaje_id, linea, "Vinculada.")

    async def descartar(self, publicacion_id: str, quien: str, intento: int | None,
                        mensaje_id: int | None = None) -> Resultado:
        async def linea(fila):
            return f"∅ Sin vínculo, marcada por {quien}."

        return await self._decidir(self.store.descartar, publicacion_id, quien, intento, mensaje_id, linea,
                                   "Marcada sin vínculo.")

    async def guardar(self, publicacion_id: str, vinculos: dict[str, list[int]], quien: str) -> Resultado:
        """Edición desde el panel (0..N de cada tipo); también deja el aviso de Telegram al día."""
        if not await self.store.guardar(publicacion_id, vinculos, quien):
            return Resultado(False, "No existe esa publicación.")
        fila = await self.store.obtener(publicacion_id)
        await self._cerrar_aviso(fila, await self._linea_resuelta(fila))
        return Resultado(True, "Guardada.")

    async def catalogo_y_eventos(self) -> tuple[list, list]:
        """Lo que se puede vincular: programas y seminarios del sitio, y los próximos eventos."""
        return await self.catalogo.listar(), await self.eventos.listar(texto=None, desde=self.ahora(), limite=100)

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
