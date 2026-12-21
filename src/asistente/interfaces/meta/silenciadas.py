"""Conversaciones silenciadas: cuándo se silencia una, el aviso por Telegram y lo que se decide desde ahí.

Se silencia por ráfaga (demasiados mensajes en pocos minutos) o porque parece escribir otro bot. Una
conversación silenciada no recibe respuesta; vuelve sola tras un rato sin mensajes, salvo que una persona la
silencie para siempre. El aviso no lleva textos ni datos de la persona que escribe.
"""

import logging
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from asistente.application.deteccion_bot import DetectorBots, debe_silenciar, describir
from asistente.infrastructure.meta.models import EventoMeta
from asistente.infrastructure.meta.silenciadas import SilenciadasStore

log = logging.getLogger(__name__)

PREFIJO = "s"
_DATO = re.compile(rf"{PREFIJO}:([rpn]):([0-9]{{1,9}})(?::([0-9]{{1,9}}))?")
_CANALES = {"instagram": "Instagram", "messenger": "Facebook"}
_MOTIVOS = {"rafaga": "ráfaga de mensajes", "bot": "parece escribir otro bot", "manual": "silenciada a mano"}
Botones = list[list[tuple[str, str]]]


class Silenciadas:
    def __init__(self, store: SilenciadasStore, telegram=None, *, base_url: str = "", zona: ZoneInfo | None = None,
                 mensajes: int = 15, minutos: float = 3, reanudar_minutos: float = 60, deteccion: bool = True,
                 detector: DetectorBots | None = None, ahora=lambda: datetime.now(UTC),
                 botones: bool = True, enlace_panel: bool = False) -> None:
        self.store, self.telegram = store, telegram
        self.detector = detector or DetectorBots()
        self._base = base_url.strip().rstrip("/")
        self._zona = zona or ZoneInfo("UTC")
        self._mensajes, self._minutos, self._reanudar, self._deteccion = mensajes, minutos, reanudar_minutos, deteccion
        self._ahora = ahora
        self.botones = botones  # False si nadie atiende los botones de Telegram (sin webhook)
        self.enlace_panel = enlace_panel  # la pantalla /admin/silenciadas existe

    # --- En el consumidor ----------------------------------------------------------------------------

    async def revisar(self, evento: EventoMeta, texto: str, bandeja) -> bool:
        """True si el mensaje no debe contestarse: la conversación está silenciada o este mensaje la silencia.

        `texto` es lo que se escribió (vacío si fue una pulsación); `bandeja` cuenta los mensajes recientes.
        """
        conversacion = evento.conversation_id
        fila = await self.store.silenciada(conversacion)
        desde = None
        if fila is None:
            # Lo que mandó antes de que la reanudaran no cuenta para volver a silenciarla.
            desde = await self.store.reanudada_en(conversacion)
        else:
            sin_escribir = evento.occurred_at - fila["ultimo_mensaje"]
            if fila["permanente"] or sin_escribir < timedelta(minutes=self._reanudar):
                await self.store.tocar(fila["id"], evento.occurred_at)
                return True
            if await self.store.reanudar(fila["id"], fila["episodio"], "automático", self._ahora()):
                self.detector.olvidar(conversacion)
                await self._cerrar_aviso(fila["mensaje_id"], fila, f"▶️ Reanudada sola tras {self._reanudar:g} minutos sin mensajes.")
        cantidad = await bandeja.contar_recientes(evento, self._minutos, desde)
        senales = self.detector.evaluar(conversacion, texto, evento.occurred_at) if self._deteccion else ()
        if cantidad > self._mensajes:
            motivo = "rafaga"
        elif debe_silenciar(senales):
            motivo = "bot"
        else:
            return False
        datos = {"senales": list(senales), "mensajes": cantidad, "minutos": self._minutos}
        fila = await self.store.silenciar(
            conversacion, evento.channel, evento.account_id, motivo, datos, self._ahora(), evento.occurred_at)
        log.warning("Conversación silenciada (%s, %s)", evento.channel, motivo)
        await self._avisar(fila)
        return True

    async def tocar(self, evento: EventoMeta) -> None:
        """Durante una pausa: anota que una silenciada siguió escribiendo, para que no vuelva sola."""
        fila = await self.store.silenciada(evento.conversation_id)
        if fila is not None:
            await self.store.tocar(fila["id"], evento.occurred_at)

    def registrar_envio(self, conversacion: str, texto: str, momento: datetime) -> None:
        self.detector.registrar_envio(conversacion, texto, momento)

    # --- Telegram ------------------------------------------------------------------------------------

    def _texto(self, fila: dict) -> str:
        datos = fila["senales"] or {}
        canal = _CANALES.get(fila["channel"], fila["channel"])
        lineas = [f"🔇 Conversación silenciada en {canal}", "", f"Motivo: {_MOTIVOS.get(fila['motivo'], fila['motivo'])}."]
        if datos.get("senales"):
            lineas.append(f"Señales: {describir(datos['senales'])}.")
        if datos.get("mensajes"):
            lineas.append(f"Mensajes: {datos['mensajes']} en {datos.get('minutos', self._minutos):g} minutos.")
        lineas.append(f"Desde: {fila['desde'].astimezone(self._zona).strftime('%d/%m %H:%M')}.")
        lineas += ["", "No se le responde mientras tanto. " + (
            "Quedó silenciada siempre: no vuelve sola." if fila["permanente"]
            else f"Si no escribe en {self._reanudar:g} minutos, vuelve a responder sola.")]
        return "\n".join(lineas)

    @staticmethod
    def _botones_decision(fila: dict) -> Botones:
        base = f"{PREFIJO}:%s:{fila['id']}:{fila['episodio']}"
        return [[("▶️ Reanudar", base % "r")] + ([] if fila["permanente"] else [("🔇 Silenciar siempre", base % "p")])]

    async def _avisar(self, fila: dict) -> None:
        """Un solo aviso por silencio. Si Telegram falla queda en el log: el silencio igual rige."""
        if self.telegram is None:
            return
        botones = self._botones_decision(fila) if self.botones else []
        if self.enlace_panel and self._base.startswith("https://"):
            botones.append([("Ver en el panel", f"{self._base}/admin/silenciadas")])
        try:
            mensaje_id, motivo = await self.telegram.enviar_con_botones(self._texto(fila), botones)
            if mensaje_id is None:
                log.warning("No se pudo avisar por Telegram una conversación silenciada (%s)", motivo)
                return
            await self.store.fijar_mensaje(fila["id"], fila["episodio"], mensaje_id)
        except Exception as exc:
            log.warning("No se pudo avisar por Telegram una conversación silenciada (%s)", type(exc).__name__)

    async def _cerrar_aviso(self, mensaje_id: int | None, fila: dict, linea: str, botones: Botones | None = None) -> None:
        if self.telegram is None or not mensaje_id:
            return
        try:
            ok, motivo = await self.telegram.editar(mensaje_id, f"{self._texto(fila)}\n\n{linea}", botones)
            if not ok:
                log.warning("No se pudo actualizar el aviso de una conversación silenciada (%s)", motivo)
        except Exception as exc:
            log.warning("No se pudo actualizar el aviso de una conversación silenciada (%s)", type(exc).__name__)

    async def _fila_siguiente(self, fila: dict) -> Botones:
        if await self.store.siguiente(fila["id"]) is None:
            return []
        return [[("⏭ Siguiente", f"{PREFIJO}:n:{fila['id']}")]]

    async def enviar_siguiente(self, despues_de: int = 0) -> str:
        """Manda la que sigue a `despues_de` con sus botones. Devuelve qué decir si no hubo nada que mandar."""
        fila = await self.store.siguiente(despues_de)
        if fila is None:
            return "No hay más conversaciones silenciadas." if despues_de else "No hay conversaciones silenciadas."
        mensaje_id, motivo = await self.telegram.enviar_con_botones(
            self._texto(fila), [*self._botones_decision(fila), *await self._fila_siguiente(fila)])
        return "" if mensaje_id is not None else f"Telegram no aceptó el aviso ({motivo})."

    async def pulsar(self, dato: str, mensaje_id: int | None, usuario_id: str) -> str | None:
        """Atiende un botón. Devuelve qué mostrar, o None si el dato no es de las silenciadas."""
        partes = _DATO.fullmatch(dato)
        if partes is None:
            return None
        accion, id, episodio = partes[1], int(partes[2]), partes[3]
        if accion == "n":
            return await self.enviar_siguiente(id)
        if episodio is None:
            return "Ese aviso es viejo: la conversación ya se resolvió o se silenció de nuevo."
        return (await self.decidir(accion, id, int(episodio), f"telegram:{usuario_id}", mensaje_id))[1]

    async def decidir(self, accion: str, id: int, episodio: int, quien: str, mensaje_id: int | None = None,
                     viejo: str = "Ese aviso es viejo: la conversación ya se resolvió o se silenció de nuevo.") -> tuple[bool, str]:
        """Reanuda («r») o silencia siempre («p») un episodio. Devuelve (se hizo, qué decir): lo usan Telegram y el panel."""
        fila = await self.store.obtener(id)
        if fila is None or fila["episodio"] != episodio:
            return False, viejo
        if accion == "r":
            if not await self.store.reanudar(id, fila["episodio"], quien, self._ahora()):
                return False, "Ya estaba reanudada."
            self.detector.olvidar(fila["conversation_id"])  # si no, las señales viejas la silencian de nuevo
            fila = await self.store.obtener(id)
            await self._cerrar_aviso(mensaje_id, fila, f"▶️ Reanudada por {quien}.", await self._fila_siguiente(fila))
            return True, "Reanudada."
        if not await self.store.hacer_permanente(id, fila["episodio"]):
            return False, "Ya estaba reanudada." if fila["estado"] == "reanudada" else "Ya estaba silenciada siempre."
        fila = await self.store.obtener(id)
        botones = [[("▶️ Reanudar", f"{PREFIJO}:r:{id}:{fila['episodio']}")], *await self._fila_siguiente(fila)]
        await self._cerrar_aviso(mensaje_id, fila, f"🔇 Silenciada siempre por {quien}.", botones)
        return True, "Silenciada siempre."
