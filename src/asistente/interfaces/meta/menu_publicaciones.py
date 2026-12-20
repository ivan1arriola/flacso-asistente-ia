"""Elegir a mano, desde Telegram, a qué corresponde una publicación.

No guarda estado propio: lo que se marca queda en las columnas «sugerido» del aviso, que es lo que se confirma.
Cada botón lleva el número de intento, así que los de un aviso anterior no cambian nada.
"""

import logging
import re

from asistente.domain.busqueda import puntaje_clave
from asistente.domain.programas import Categoria
from asistente.interfaces.meta.publicaciones import (
    PREFIJO, REEMPLAZADO, SIN_AVISO, Publicaciones, es_de_otro_aviso, sugerido_de,
)

log = logging.getLogger(__name__)
POR_PAGINA = 8
MAX_TITULO = 60
_UMBRAL = 0.5
_TIPO = {"o": "programas", "s": "seminarios", "e": "eventos"}
_ROTULO = {"o": "Posgrados", "s": "Seminarios", "e": "Eventos próximos"}
# 40 (publicación) + 9 (intento) + 8 (id) caben, con el prefijo, en los 64 bytes de callback_data.
_DATO = re.compile(r"p:([elvbr]):([0-9_]{1,40}):([0-9]{1,9})(?::([ose])([0-9]{1,8}))?")
RESUELTA = "Esa publicación ya está resuelta."
SIN_CAMBIOS = "No pude actualizar el mensaje. Probá de nuevo."
MARCA_PERDIDA = "No pude actualizar el mensaje. Volvé a elegir desde «Elegir»."

Botones = list[list[tuple[str, str]]]


class MenuPublicaciones:
    def __init__(self, servicio: Publicaciones) -> None:
        self._s = servicio

    async def pulsar(self, dato: str, mensaje_id: int | None) -> str | None:
        """Atiende un botón del menú. Devuelve qué mostrar, o None si el dato no es de este menú."""
        partes = _DATO.fullmatch(dato)
        if partes is None or mensaje_id is None or (partes[1] in "lv") != (partes[4] is not None):
            return None
        accion, publicacion_id, intento, letra, numero = partes[1], partes[2], int(partes[3]), partes[4], partes[5]
        async with self._s.candado:
            if accion == "r":
                return await self._corregir(publicacion_id, intento, mensaje_id)
            fila = await self._s.store.obtener(publicacion_id)
            if fila is None or fila["estado"] not in ("preguntada", "avisando"):
                return SIN_AVISO if fila and fila["estado"] == "pendiente" else RESUELTA
            if es_de_otro_aviso(fila, intento, mensaje_id):
                return REEMPLAZADO
            if accion == "e":
                return await self._editar(fila, mensaje_id, self._categorias(fila))
            if accion == "b":
                return await self._resumen(fila, mensaje_id)
            if accion == "l":
                return await self._listar(fila, mensaje_id, letra, int(numero))
            return await self._marcar(fila, mensaje_id, letra, int(numero))

    async def buscar(self, mensaje_id: int, consulta: str) -> str:
        """Respuesta de una persona a un aviso: vuelve a mandarlo con los programas que coinciden con lo que escribió."""
        consulta = " ".join(consulta.split())[:200]
        async with self._s.candado:
            fila = await self._s.store.por_mensaje(mensaje_id)
            if fila is None:
                return "No encontré una publicación en ese mensaje. Usá /pendientes."
            if fila["estado"] == "pendiente":
                return SIN_AVISO
            if fila["estado"] not in ("preguntada", "avisando"):
                return f"{RESUELTA} Para cambiarla, tocá el botón de su mensaje."
            candidatos, fallas = [], []
            for letra in _TIPO:
                try:
                    candidatos += [(letra, *item) for item in await self._opciones(letra)]
                except Exception as exc:
                    fallas.append(exc)
            if fallas and not candidatos:
                return self._sin_catalogo(fallas[0])
            puntuados = [(puntaje_clave(consulta, f"{nombre} {extra}"), letra, id_, nombre)
                         for letra, id_, nombre, extra in candidatos]
            mejores = sorted((p for p in puntuados if p[0] >= _UMBRAL), key=lambda p: -p[0])[:POR_PAGINA]
            if not mejores:
                return f"No encontré nada parecido a «{consulta}». Probá con otras palabras o tocá «Elegir»."
            marcados = sugerido_de(fila)
            botones = [[self._boton(fila, letra, id_, nombre, marcados)] for _, letra, id_, nombre in mejores]
            texto = f"{await self._texto(fila)}\n\nCoincidencias con «{consulta}»:"
            nuevo, motivo = await self._s.telegram.enviar_con_botones(texto, [*botones, self._volver(fila)])
            if nuevo is None:
                return f"Telegram no aceptó el mensaje ({motivo})."
            await self._s.store.avisada(fila["publicacion_id"], nuevo)
            ok, motivo = await self._s.telegram.editar(mensaje_id, f"📌 {fila['enlace']}\n\n⬇️ Sigue más abajo.", None)
            if not ok:  # sus botones ya no valen: el aviso vigente es el nuevo
                log.warning("No se pudo cerrar el aviso anterior (%s)", motivo)
            return ""

    # --- Pasos del menú ------------------------------------------------------------------------------

    async def _corregir(self, publicacion_id: str, intento: int, mensaje_id: int) -> str:
        if not await self._s.store.reabrir(publicacion_id, intento, mensaje_id):
            return "Esa publicación ya cambió. Usá /pendientes."
        fila = await self._s.store.obtener(publicacion_id)
        # Sin nada vinculado solo queda elegir: se ahorra un toque.
        hay = any(sugerido_de(fila).values())
        if await (self._resumen(fila, mensaje_id) if hay else self._editar(fila, mensaje_id, self._categorias(fila))):
            return "La reabrí, pero no pude actualizar el mensaje. Usá /pendientes."
        return "Reabierta. Hasta que confirmes, el asistente no usa su vínculo."

    async def _listar(self, fila: dict, mensaje_id: int, letra: str, pagina: int) -> str:
        try:
            opciones = await self._opciones(letra)
        except Exception as exc:
            return self._sin_catalogo(exc)
        marcados = sugerido_de(fila)
        # Lo marcado que ya no está en el sitio (un evento pasado) va primero, para poder quitarlo.
        ids = {i for i, *_ in opciones}
        opciones = [(i, f"#{i} (ya no está en el sitio)", "") for i in marcados[_TIPO[letra]] if i not in ids] + opciones
        if not opciones:
            return f"No hay {_ROTULO[letra].lower()} para elegir."
        ultima = (len(opciones) - 1) // POR_PAGINA
        pagina = min(pagina, ultima)
        botones = [[self._boton(fila, letra, id_, nombre, marcados)]
                   for id_, nombre, _ in opciones[pagina * POR_PAGINA:(pagina + 1) * POR_PAGINA]]
        paginas = [(t, self._dato("l", fila, f"{letra}{p}"))
                   for t, p in (("◀️ Anteriores", pagina - 1), ("Más ▶️", pagina + 1)) if 0 <= p <= ultima]
        return await self._editar(fila, mensaje_id, [*botones, *([paginas] if paginas else []), self._volver(fila)],
                                  f"{_ROTULO[letra]} ({pagina + 1} de {ultima + 1}):")

    async def _marcar(self, fila: dict, mensaje_id: int, letra: str, id_: int) -> str:
        despues = sugerido_de(fila)
        tipo = despues[_TIPO[letra]]
        if id_ in tipo:
            tipo.remove(id_)
        else:
            try:
                if id_ not in (i for i, *_ in await self._opciones(letra)):
                    return "Esa opción ya no está disponible."
            except Exception as exc:
                return self._sin_catalogo(exc)
            tipo.append(id_)
        if not await self._s.store.marcar(fila["publicacion_id"], fila["intento"], despues):
            return REEMPLAZADO
        fila = await self._s.store.obtener(fila["publicacion_id"])
        if await self._resumen(fila, mensaje_id):
            # No se sabe qué muestra el mensaje (un timeout pudo aplicarse): se vacía, para no confirmar algo que nadie vio.
            await self._s.store.marcar(fila["publicacion_id"], fila["intento"], {t: [] for t in despues})
            return MARCA_PERDIDA
        return ""

    async def _resumen(self, fila: dict, mensaje_id: int) -> str:
        publicacion_id = fila["publicacion_id"]
        botones = self._s.botones(publicacion_id, fila["intento"], any(sugerido_de(fila).values()))
        return await self._editar(fila, mensaje_id, botones + await self._s.fila_siguiente(publicacion_id))

    # --- Piezas --------------------------------------------------------------------------------------

    async def _opciones(self, letra: str) -> list[tuple[int, str, str]]:
        """(id, nombre, otras formas de nombrarlo) de lo que se puede vincular."""
        if letra == "e":
            eventos = await self._s.eventos.listar(texto=None, desde=self._s.ahora(), limite=50)
            return [(e.id, e.titulo, "") for e in eventos]
        categoria = Categoria.OFERTA if letra == "o" else Categoria.SEMINARIO
        programas = [p for p in await self._s.catalogo.listar() if p.categoria is categoria]
        return [(p.id, p.nombre, " ".join((p.abreviacion, *p.alias))) for p in sorted(programas, key=lambda p: p.nombre)]

    @staticmethod
    def _sin_catalogo(exc: Exception) -> str:
        log.warning("Sin catálogo para elegir el vínculo (%s)", type(exc).__name__)
        return "El sitio web no respondió. Probá de nuevo en un momento."

    @staticmethod
    def _dato(accion: str, fila: dict, resto: str = "") -> str:
        return f"{PREFIJO}:{accion}:{fila['publicacion_id']}:{fila['intento']}" + (f":{resto}" if resto else "")

    def _boton(self, fila: dict, letra: str, id_: int, nombre: str, marcados: dict[str, list[int]]) -> tuple[str, str]:
        marca = "✓ " if id_ in marcados[_TIPO[letra]] else ""
        corto = nombre if len(nombre) <= MAX_TITULO else f"{nombre[:MAX_TITULO - 1]}…"
        return f"{marca}{corto}", self._dato("v", fila, f"{letra}{id_}")

    def _volver(self, fila: dict) -> list[tuple[str, str]]:
        return [("↩️ Volver", self._dato("b", fila))]

    def _categorias(self, fila: dict) -> Botones:
        return [*([(rotulo, self._dato("l", fila, f"{letra}0"))] for letra, rotulo in _ROTULO.items()), self._volver(fila)]

    async def _texto(self, fila: dict) -> str:
        sugerido = sugerido_de(fila)
        nombres = await self._s.nombres(sugerido) if any(sugerido.values()) else ""
        return self._s.texto_aviso(fila["epigrafe"], fila["enlace"], nombres)

    async def _editar(self, fila: dict, mensaje_id: int, botones: Botones, pie: str = "") -> str:
        texto = await self._texto(fila) + (f"\n\n{pie}" if pie else "")
        ok, motivo = await self._s.telegram.editar(mensaje_id, texto, botones)
        if not ok:
            log.warning("No se pudo actualizar el aviso de la publicación (%s)", motivo)
        return "" if ok else SIN_CAMBIOS
