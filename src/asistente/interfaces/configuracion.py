"""Configuración viva: lo que se fija en el panel se aplica sin recrear el contenedor.

Orden al aplicar: validar (mismas reglas que el arranque) → probar Gemini si cambió → detener la integración
vigente → arrancar la nueva → guardar. Nunca corren dos consumidores a la vez (restricción de una instancia).
Si la nueva no arranca o no se puede guardar, se vuelve a la configuración anterior.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from pydantic import ValidationError

from asistente.config import EDITABLES, RIESGO, Settings, con_ajustes
from asistente.infrastructure.storage.configuracion import ConfiguracionStore
from asistente.meta_container import build_meta_runtime

log = logging.getLogger("asistente.admin")

_GEMINI = ("gemini_api_key", "gemini_model", "gemini_fallback_model", "gemini_thinking_level")
_MAX_VALOR = 4096


async def sonda_gemini(clave: str, modelo: str, nivel: str) -> None:
    """Un pedido mínimo a Gemini. Lanza si la clave o el modelo no sirven."""
    from asistente.application.llm import Message
    from asistente.infrastructure.gemini.client import GeminiClient

    cliente = GeminiClient(clave, modelo, nivel)
    try:
        await asyncio.wait_for(cliente.generate(
            [Message(role="user", text="Respondé solo: ok")], "Respondé solo con la palabra ok.", [],
        ), timeout=40)
    finally:
        await cliente.close()


class ConfiguracionViva:
    def __init__(self, estado, base: Settings, store: ConfiguracionStore,
                 sonda: Callable[[str, str, str], Awaitable[None]] = sonda_gemini,
                 construir=build_meta_runtime) -> None:
        self._estado = estado  # app.state: acá viven `settings` y `runtime`
        self.base = base
        self.store = store
        self.sonda = sonda
        self._construir = construir
        self.ajustes: dict[str, str] = {}
        self._lock = asyncio.Lock()
        estado.settings = base
        estado.runtime = None

    @property
    def efectivos(self) -> Settings:
        return self._estado.settings

    def origen(self, variable: str) -> str:
        return "panel" if variable in self.ajustes else ".env"

    async def iniciar(self) -> None:
        try:
            ajustes = await self.store.leer()
            efectivos = con_ajustes(self.base, ajustes)
        except Exception as exc:
            # Sin la base o con un valor guardado inválido se arranca con el .env: nunca más permisivo.
            log.warning("No se pudo cargar la configuración del panel (%s); se usa el .env", type(exc).__name__)
            ajustes, efectivos = {}, self.base
        try:
            runtime = self._enlazar(self._construir(efectivos))
        except ValueError as exc:
            # Configuración incompleta (p. ej. moderación sin token): el panel sigue accesible para corregirla.
            log.error("No se pudo armar la integración con Meta: %s", exc)
            runtime = None
        if runtime is not None:
            await runtime.start()
        self.ajustes = ajustes
        self._estado.settings = efectivos
        self._estado.runtime = runtime

    def _enlazar(self, runtime):
        """Le da al runtime nuevo la vía para pausar y reanudar desde Telegram."""
        pausa = getattr(runtime, "pausa", None)
        if pausa is not None:
            pausa.fijar = self.fijar_pausa
        return runtime

    async def fijar_pausa(self, pausada: bool, usuario: str) -> str | None:
        """Pausa o reanuda las respuestas al instante, sin reconstruir la integración.

        Guarda el ajuste igual que el panel (con su historial) y lo aplica al consumidor en marcha: un freno de
        emergencia no puede esperar a que se drene y se rearme todo. Devuelve un motivo de rechazo, o None.
        """
        valor = "true" if pausada else "false"
        async with self._lock:
            ajustes = self.ajustes | {"respuestas_pausadas": valor}
            try:
                nuevos = con_ajustes(self.base, ajustes)
                await self.store.guardar({"respuestas_pausadas": valor}, [], usuario)
            except Exception as exc:
                log.warning("No se pudo guardar la pausa (%s)", type(exc).__name__)
                return "No se pudo guardar el cambio. Probá de nuevo o hacelo desde el panel."
            self.ajustes = ajustes
            self._estado.settings = nuevos
            for nombre in ("consumidor", "consumidor_comentarios"):
                if (consumidor := getattr(self._estado.runtime, nombre, None)) is not None:
                    consumidor.pausada = pausada
            log.info("Configuración cambiada por %s: respuestas_pausadas", usuario)
            return None

    async def aplicar(self, valores: dict[str, str], restaurar: list[str], usuario: str,
                      confirmacion: str = "") -> str | None:
        """Devuelve un motivo de rechazo, o None si quedó aplicado. Los mensajes nunca incluyen valores."""
        # Si se cae el pedido HTTP a mitad del reemplazo, este sigue igual: si no, la integración quedaría detenida.
        return await asyncio.shield(self._aplicar(valores, restaurar, usuario, confirmacion))

    async def _aplicar(self, valores: dict[str, str], restaurar: list[str], usuario: str,
                       confirmacion: str) -> str | None:
        ajenas = sorted((set(valores) | set(restaurar)) - set(EDITABLES))
        if ajenas:
            return "No se pueden cambiar desde el panel: " + ", ".join(ajenas) + "."
        for variable, valor in valores.items():
            if len(valor) > _MAX_VALOR or any(c in valor for c in "\r\n\x00"):
                return f"El valor de {variable} no puede tener saltos de línea ni ser tan largo."
        if not valores and not restaurar:
            return "No hay cambios para aplicar."

        async with self._lock:
            anteriores = self.efectivos
            nuevos_ajustes = {k: v for k, v in self.ajustes.items() if k not in restaurar} | valores
            try:
                nuevos = con_ajustes(self.base, nuevos_ajustes)
            except ValidationError as exc:
                variables = sorted({str(e["loc"][0]) for e in exc.errors() if e.get("loc")})
                return "Valor inválido en: " + ", ".join(variables) + "."
            # Comparar lo efectivo (no lo enviado) cubre también «volver al valor del .env».
            riesgosas = [v for v in RIESGO if getattr(nuevos, v) != getattr(anteriores, v)]
            if riesgosas and confirmacion.strip() != "CONFIRMAR":
                return "Para cambiar " + ", ".join(riesgosas) + " hay que escribir CONFIRMAR en la zona de riesgo."
            if nuevos.entorno == "produccion" and (problemas := nuevos.problemas_produccion()):
                return " ".join(problemas)

            cambiaron_gemini = any(getattr(nuevos, v) != getattr(anteriores, v) for v in _GEMINI)
            clave = nuevos.gemini_api_key.get_secret_value()
            if cambiaron_gemini and clave:
                modelos = [nuevos.gemini_model, *([nuevos.gemini_fallback_model] if nuevos.gemini_fallback_model else [])]
                for modelo in modelos:
                    try:
                        await self.sonda(clave, modelo, nuevos.gemini_thinking_level)
                    except Exception as exc:
                        return f"Gemini no aceptó la configuración con el modelo {modelo} ({type(exc).__name__}). No se cambió nada."

            try:
                nuevo_runtime = self._enlazar(self._construir(nuevos))
            except ValueError as exc:
                return f"{exc} No se cambió nada."

            viejo = self._estado.runtime
            if viejo is not None:
                # Drenar antes de soltarlo: mientras tanto los webhooks siguen entrando a la bandeja.
                await viejo.detener_consumidores()
            # Mientras se reemplaza, nadie debe usar el runtime que se está cerrando.
            self._estado.runtime = None
            if viejo is not None:
                await viejo.close()
            try:
                if nuevo_runtime is not None:
                    await nuevo_runtime.start()
                await self.store.guardar(valores, [v for v in restaurar if v in self.ajustes], usuario)
            except Exception as exc:
                log.warning("No se pudo aplicar la configuración (%s); se vuelve a la anterior", type(exc).__name__)
                if nuevo_runtime is not None:
                    await nuevo_runtime.close()
                if await self._restaurar(anteriores):
                    return f"No se pudo aplicar ({type(exc).__name__}). Se volvió a la configuración anterior."
                return f"No se pudo aplicar ({type(exc).__name__}) y la integración con Meta quedó detenida: revise la configuración."

            self.ajustes = nuevos_ajustes
            self._estado.settings = nuevos
            self._estado.runtime = nuevo_runtime
            log.info("Configuración cambiada por %s: %s", usuario, ", ".join(sorted([*valores, *restaurar])))
            return None

    async def _restaurar(self, anteriores: Settings) -> bool:
        """True si la integración anterior volvió a andar (o no había); False si quedó detenida."""
        runtime = None
        try:
            runtime = self._enlazar(self._construir(anteriores))
            if runtime is not None:
                await runtime.start()
        except Exception as exc:
            log.error("La integración quedó detenida tras un cambio fallido (%s)", type(exc).__name__)
            self._estado.runtime = None
            if runtime is not None:
                await runtime.close()
            return False
        self._estado.runtime = runtime
        return True

    async def cerrar(self) -> None:
        if self._estado.runtime is not None:
            await self._estado.runtime.close()
            self._estado.runtime = None
        await self.store.close()
