import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from asistente.application.llm import Message


@dataclass(frozen=True)
class Limits:
    """Límites de historial, texto y propuestas configurables de frecuencia y capacidad."""

    history_max_messages: int = 30
    max_user_text_chars: int = 2000
    # Propuesta de límite por persona (ventana deslizante). 0 = sin límite por ventana.
    ventana_frecuencia_segundos: float = 60.0
    max_mensajes_por_ventana: int = 8
    # Turnos extra permitidos en la ventana cuando hay un pedido de información activo
    # (permite confirmar, corregir o cancelar tras haber enviado varios fragmentos).
    margen_pedido_activo: int = 4
    # Protección global de llamadas a la IA en la ventana. 0 = sin tope global.
    max_llamadas_ia_globales_por_ventana: int = 120
    # Tope de mensajes simultáneos esperando el bloqueo de una misma sesión. 0 = sin tope.
    max_en_espera_por_sesion: int = 4


class Admision(Enum):
    """Resultado de pedir un turno: el aviso de límite sale solo en el primer rechazo de la ráfaga."""

    ADMITIDO = "admitido"
    PRIMER_RECHAZO = "primer_rechazo"
    RECHAZO_REPETIDO = "rechazo_repetido"


_MAX_AVISADAS = 256


class LimitadorFrecuencia:
    """Controla la ráfaga de mensajes por sesión y el tope global de llamadas al modelo."""

    def __init__(
        self,
        limits: Limits,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limits = limits
        self._reloj = reloj
        self._por_sesion: dict[str, deque[float]] = {}
        self._globales_ia: deque[float] = deque()
        # Sesiones a las que ya se les avisó el límite, con la hora del aviso: a lo sumo uno por ventana.
        self._avisadas: dict[str, float] = {}

    def _limpiar(self, cola: deque[float], ahora: float) -> None:
        ventana = self._limits.ventana_frecuencia_segundos
        if ventana <= 0:
            cola.clear()
            return
        limite = ahora - ventana
        while cola and cola[0] <= limite:
            cola.popleft()

    def rechazar(self, session_key: str) -> Admision:
        """Registra un rechazo: el primero de la ráfaga se avisa, los siguientes se callan."""
        ahora = self._reloj()
        vigente = ahora - self._limits.ventana_frecuencia_segundos
        if len(self._avisadas) >= _MAX_AVISADAS:
            self._avisadas = {k: t for k, t in self._avisadas.items() if t > vigente}
        if self._avisadas.get(session_key, vigente) > vigente:
            return Admision.RECHAZO_REPETIDO
        self._avisadas[session_key] = ahora
        return Admision.PRIMER_RECHAZO

    def admitir_mensaje(self, session_key: str, *, pedido_activo: bool = False) -> Admision:
        """Admite el turno si está dentro de la cuota de la sesión; si no, primer rechazo o repetido."""
        tope_base = self._limits.max_mensajes_por_ventana
        ventana = self._limits.ventana_frecuencia_segundos
        if tope_base <= 0 or ventana <= 0:
            return Admision.ADMITIDO
        ahora = self._reloj()
        cola = self._por_sesion.get(session_key)
        if cola is not None:
            self._limpiar(cola, ahora)
            if not cola:
                self._por_sesion.pop(session_key, None)
                cola = None
        tope = tope_base + (max(0, self._limits.margen_pedido_activo) if pedido_activo else 0)
        if cola is not None and len(cola) >= tope:
            return self.rechazar(session_key)
        if cola is None:
            cola = deque()
            self._por_sesion[session_key] = cola
        cola.append(ahora)
        return Admision.ADMITIDO

    def admitir_llamada_ia(self) -> bool:
        """Devuelve True si no se superó el tope global de llamadas al proveedor en la ventana."""
        tope = self._limits.max_llamadas_ia_globales_por_ventana
        ventana = self._limits.ventana_frecuencia_segundos
        if tope <= 0 or ventana <= 0:
            return True
        ahora = self._reloj()
        self._limpiar(self._globales_ia, ahora)
        if len(self._globales_ia) >= tope:
            return False
        self._globales_ia.append(ahora)
        return True


def trim_history(history: list[Message], max_messages: int) -> list[Message]:
    """Recorta por el principio sin dejar un resultado de herramienta huérfano:
    los proveedores rechazan un historial que no empieza con un turno del usuario."""
    if len(history) <= max_messages:
        return history
    trimmed = history[-max_messages:]
    while trimmed and trimmed[0].role != "user":
        trimmed = trimmed[1:]
    return trimmed
