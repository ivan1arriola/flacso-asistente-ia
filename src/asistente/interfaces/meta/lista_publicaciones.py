"""Ver todas las publicaciones desde Telegram (/ver) y abrir una para vincularla a mano.

Mirar no cambia nada: una publicación ya resuelta solo se reabre con el botón de su mensaje.
"""

import logging
import re
from datetime import UTC

from asistente.infrastructure.meta.publicaciones import codigo_de_publicacion
from asistente.interfaces.meta.publicaciones import PREFIJO, Publicaciones, es_media_id

log = logging.getLogger(__name__)
POR_PAGINA = 8
MAX_LINEA = 70
FILTROS = {
    "p": ("Pendientes", ("pendiente", "avisando", "preguntada")),
    "v": ("Vinculadas", ("etiquetada",)),
    "s": ("Sin vínculo", ("sin_vinculo",)),
}
_CON_USUARIO = re.compile(r"(?<=instagram\.com)/[\w.]+(?=/(?:p|reel|reels|tv)/)")  # así los copia el navegador
_PAGINA = re.compile(r"p:t:([pvs])([0-9]{1,4})")

Botones = list[list[tuple[str, str]]]


def codigo_en(texto: str) -> str:
    """El código de la primera publicación de Instagram enlazada en el texto, o vacío."""
    return next((c for p in _CON_USUARIO.sub("", texto).split()
                 if (c := codigo_de_publicacion(p, solo_enlace=True))), "")


class ListaPublicaciones:
    def __init__(self, servicio: Publicaciones) -> None:
        self._s = servicio

    async def enviar(self) -> None:
        cuentas = await self._cuentas()
        inicial = next((letra for letra in FILTROS if cuentas[letra]), None)
        if inicial is None:
            await self._s.telegram.enviar("Todavía no hay publicaciones. Usá /publicaciones para buscarlas.")
            return
        _, motivo = await self._s.telegram.enviar_con_botones(*await self._pagina(inicial, 0, cuentas))
        if motivo:
            log.warning("No se pudo mandar la lista de publicaciones (%s)", motivo)

    async def pulsar(self, dato: str, mensaje_id: int | None) -> str | None:
        """Atiende un botón de la lista. Devuelve qué mostrar, o None si el dato no es de la lista."""
        if dato.startswith(f"{PREFIJO}:o:") and es_media_id(dato[4:]):
            return await self._s.abrir(dato[4:])
        partes = _PAGINA.fullmatch(dato)
        if partes is None or mensaje_id is None:
            return None
        texto, botones = await self._pagina(partes[1], int(partes[2]), await self._cuentas())
        ok, motivo = await self._s.telegram.editar(mensaje_id, texto, botones)
        if not ok:
            log.warning("No se pudo actualizar la lista de publicaciones (%s)", motivo)
        return "" if ok else "No pude actualizar la lista. Probá de nuevo con /ver."

    async def _cuentas(self) -> dict[str, int]:
        por_estado = await self._s.store.contar_por_estado()
        return {letra: sum(por_estado.get(e, 0) for e in estados) for letra, (_, estados) in FILTROS.items()}

    async def _pagina(self, letra: str, pagina: int, cuentas: dict[str, int]) -> tuple[str, Botones]:
        rotulo, estados = FILTROS[letra]
        ultima = max(0, (cuentas[letra] - 1) // POR_PAGINA)
        pagina = min(pagina, ultima)
        filas = await self._s.store.pagina(estados, pagina * POR_PAGINA, POR_PAGINA)
        lineas = [f"{n}. {self._linea(f)}" for n, f in enumerate(filas, 1)] or ["No hay ninguna."]
        texto = "\n".join([f"📌 Publicaciones · {rotulo} ({pagina + 1} de {ultima + 1})", "", *lineas, "",
                           "Tocá un número para abrirla y vincularla."])
        numeros = [(str(n), f"{PREFIJO}:o:{f['publicacion_id']}") for n, f in enumerate(filas, 1)]
        paginas = [(t, f"{PREFIJO}:t:{letra}{p}")
                   for t, p in (("◀️ Anteriores", pagina - 1), ("Más ▶️", pagina + 1)) if 0 <= p <= ultima]
        filtros = [[(f"{'• ' if otra == letra else ''}{nombre} ({cuentas[otra]})", f"{PREFIJO}:t:{otra}0")]
                   for otra, (nombre, _) in FILTROS.items()]
        return texto, [*(f for f in (numeros[:4], numeros[4:], paginas) if f), *filtros]

    def _linea(self, fila: dict) -> str:
        fecha, epigrafe = fila["fecha"], fila["epigrafe"] or "sin epígrafe"
        if fecha and fecha.tzinfo is None:  # SQLite no guarda la zona
            fecha = fecha.replace(tzinfo=UTC)
        cuando = fecha.astimezone(self._s.zona).strftime("%d/%m/%y") if fecha else "sin fecha"
        return f"{cuando} · {epigrafe if len(epigrafe) <= MAX_LINEA else epigrafe[:MAX_LINEA - 1] + '…'}"
