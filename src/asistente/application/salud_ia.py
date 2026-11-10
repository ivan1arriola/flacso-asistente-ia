"""Salud del proveedor de IA: detecta que el bot se quedó sin poder responder y avisa.

El agente captura cualquier falla del proveedor y contesta con un texto de respaldo, así que
`/health` y `/ready` siguen en verde aunque Gemini rechace todas las llamadas (facturación vencida,
cuota agotada, clave revocada). Este módulo registra cada llamada real al modelo —no las respuestas
que se resuelven sin IA— y, ante una caída sostenida, dispara un aviso por el canal configurado.

Sin SDKs: clasifica por el código HTTP y por el texto del error, que es lo que cualquier proveedor
expone. El aviso nunca incluye el texto crudo de la excepción, solo mensajes fijos por tipo.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from asistente.application.llm import LLMReply, Message, ToolSpec
from asistente.application.ports import LLMClient

log = logging.getLogger(__name__)

# Tipos de falla. Los primeros cuatro no se arreglan solos: se avisan desde el primer fallo.
FACTURACION, CLAVE, MODELO, CUOTA, NO_DISPONIBLE, DESCONOCIDO = (
    "facturacion", "clave", "modelo", "cuota", "no_disponible", "desconocido",
)
_AVISO_INMEDIATO = frozenset({FACTURACION, CLAVE, MODELO})

MENSAJES = {
    FACTURACION: (
        "La cuenta de Google de Gemini tiene un saldo pendiente o la facturación está suspendida. "
        "Regularizar el pago en https://aistudio.google.com/billing"
    ),
    CLAVE: "Google rechaza la clave de API de Gemini (inválida, revocada o sin permisos). Cargar una clave nueva en el panel.",
    MODELO: "Google no encuentra o no permite el modelo de Gemini configurado. Revisar el nombre del modelo en el panel.",
    CUOTA: "Se agotó la cuota de Gemini (límite por minuto o por día). Esperar, configurar un modelo de respaldo o subir el plan.",
    NO_DISPONIBLE: "Gemini no responde (sobrecarga o tiempo de espera agotado) de forma sostenida.",
    DESCONOCIDO: "Falló una llamada a Gemini por un motivo no identificado. Revisar los logs del servicio.",
}

_FACTURACION = re.compile(r"billing|outstanding balance|payment|prepay|credit", re.I)
_CLAVE = re.compile(r"api[ _-]?key|unauthenticated|credentials", re.I)
_CODIGO = re.compile(r"\b([45]\d\d)\b")


def clasificar(error: BaseException) -> str:
    """Tipo de falla de un error del proveedor, mirando también la causa encadenada."""
    cadena: list[BaseException] = []
    actual: BaseException | None = error
    while actual is not None and len(cadena) < 4:
        cadena.append(actual)
        actual = actual.__cause__ or actual.__context__
    texto = " ".join(str(e) for e in cadena)
    codigo = next((c for c in (getattr(e, "code", None) for e in cadena) if isinstance(c, int)), None)
    if codigo is None and (m := _CODIGO.search(texto)):
        codigo = int(m.group(1))

    if codigo == 402 or (codigo == 403 and _FACTURACION.search(texto)):
        return FACTURACION
    if codigo == 429 or "RESOURCE_EXHAUSTED" in texto:
        return CUOTA
    if codigo in (401, 403) or (codigo == 400 and _CLAVE.search(texto)):
        return CLAVE
    if codigo == 404:
        return MODELO
    if codigo in (500, 502, 503, 504) or "ProveedorNoDisponible" in type(error).__name__ or "Timeout" in texto:
        return NO_DISPONIBLE
    return DESCONOCIDO


@dataclass(frozen=True)
class EstadoIA:
    """`ok` es None mientras no hubo ninguna llamada al modelo desde que arrancó el servicio."""

    ok: bool | None
    tipo: str = ""
    desde: datetime | None = None  # primer fallo de la racha actual
    ultimo_fallo: datetime | None = None
    ultimo_ok: datetime | None = None
    fallos_seguidos: int = 0

    @property
    def mensaje(self) -> str:
        return MENSAJES.get(self.tipo, "") if self.ok is False else ""


Avisar = Callable[[str], Awaitable[object]]


class SaludIA:
    """Racha de fallos del modelo y aviso por transición (cae / se recupera / recordatorio)."""

    def __init__(
        self,
        avisar: Avisar | None = None,
        reloj: Callable[[], datetime] = lambda: datetime.now(UTC),
        umbral: int = 3,
        recordatorio: timedelta = timedelta(hours=6),
    ) -> None:
        self.avisar = avisar  # se asigna al armar el canal de avisos; puede quedar en None
        self._reloj = reloj
        self._umbral = umbral
        self._recordatorio = recordatorio
        self._ok: bool | None = None
        self._tipo = ""
        self._desde: datetime | None = None
        self._ultimo_fallo: datetime | None = None
        self._ultimo_ok: datetime | None = None
        self._seguidos = 0
        self._avisado_en: datetime | None = None
        self._tareas: set[asyncio.Task] = set()  # referencias para que no las recoja el GC

    def estado(self) -> EstadoIA:
        return EstadoIA(self._ok, self._tipo, self._desde, self._ultimo_fallo, self._ultimo_ok, self._seguidos)

    async def exito(self) -> None:
        ahora = self._reloj()
        estaba_caido = self._avisado_en is not None
        desde = self._desde
        self._ok, self._tipo, self._desde, self._seguidos = True, "", None, 0
        self._ultimo_ok, self._avisado_en = ahora, None
        if estaba_caido:
            self._enviar(f"✅ Gemini volvió a responder: el asistente se recuperó (caído desde {_hora(desde)}).")

    async def fallo(self, error: BaseException) -> None:
        ahora = self._reloj()
        tipo = clasificar(error)
        if self._ok is not False:
            self._desde, self._seguidos = ahora, 0
        elif tipo != self._tipo:  # cambió el motivo (p. ej. de cuota a facturación): se reavisa
            self._avisado_en = None
        self._ok, self._tipo, self._ultimo_fallo = False, tipo, ahora
        self._seguidos += 1
        if not (tipo in _AVISO_INMEDIATO or self._seguidos >= self._umbral):
            return
        if self._avisado_en is None or ahora - self._avisado_en >= self._recordatorio:
            primera = self._avisado_en is None
            self._avisado_en = ahora
            self._enviar(
                f"⚠️ {'El asistente dejó de poder responder' if primera else 'Sigue caído el asistente'} "
                f"(desde {_hora(self._desde)}).\n{MENSAJES[tipo]}\n"
                "Mientras tanto, las personas reciben «No pudimos completar su consulta»."
            )

    def _enviar(self, texto: str) -> None:
        """Lanza el aviso aparte: la respuesta a la persona no espera a Telegram ni puede fallar por él."""
        if self.avisar is None:
            log.warning("IA caída o recuperada sin canal de aviso configurado: %s", texto.splitlines()[0])
            return
        try:
            tarea = asyncio.get_running_loop().create_task(self._entregar(texto))
        except RuntimeError:
            return
        self._tareas.add(tarea)
        tarea.add_done_callback(self._tareas.discard)

    async def _entregar(self, texto: str) -> None:
        try:
            await self.avisar(texto)
        except Exception as exc:  # un aviso fallido nunca debe afectar al bot
            log.warning("No se pudo enviar el aviso de salud de la IA (%s)", type(exc).__name__)


def _hora(momento: datetime | None) -> str:
    return momento.astimezone(UTC).strftime("%d/%m %H:%M UTC") if momento else "?"


class LLMVigilado:
    """Decorador de un `LLMClient`: cada llamada alimenta a `SaludIA`; no cambia el resultado."""

    def __init__(self, llm: LLMClient, salud: SaludIA) -> None:
        self._llm = llm
        self.salud = salud

    async def generate(
        self,
        history: list[Message],
        system_prompt: str,
        tools: list[ToolSpec],
        forzar_herramienta: str | None = None,
        obligar_herramienta: bool = False,
    ) -> LLMReply:
        try:
            respuesta = await self._llm.generate(
                history, system_prompt, tools, forzar_herramienta, obligar_herramienta
            )
        except Exception as error:
            await self.salud.fallo(error)
            raise
        await self.salud.exito()
        return respuesta

    async def close(self) -> None:
        cerrar = getattr(self._llm, "close", None) or getattr(self._llm, "aclose", None)
        if callable(cerrar):
            resultado = cerrar()
            if hasattr(resultado, "__await__"):
                await resultado
