import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Enmascarada: no aparece en repr(), errores ni logs. El valor real, con get_secret_value().
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    # Modelo de respaldo (otra cuota) para cuando el principal no está disponible. Vacío = sin respaldo.
    gemini_fallback_model: str = ""
    gemini_thinking_level: Literal["minimal", "low", "medium", "high"] = "minimal"
    # En las respuestas informativas, la IA elige la prehecha o redacta una nueva con sus datos,
    # con verificación determinista; si falla, se envía la prehecha.
    ia_redacta_respuestas: bool = False

    # Vacío = sesiones en memoria (se pierden al reiniciar). Producción:
    # postgresql+asyncpg://usuario:clave@host:5432/asistente
    database_url: str = ""

    wordpress_base_url: str = "https://flacso.edu.uy"
    timezone: str = "America/Montevideo"
    inscripciones_email: str = ""

    # Token del puente de consultas del plugin (FLACSO_METABOT_INQUIRY_TOKEN en wp-config.php).
    # Vacío = modo prueba: el proceso de más información no registra nada ni manda correos.
    flacso_inquiries_token: SecretStr = SecretStr("")

    history_max_messages: int = 30

    # --- Propuestas de límite por persona y capacidad global (pendientes de definición final) ---
    rate_limit_enabled: bool = False
    rate_limit_window_seconds: float = 60.0
    rate_limit_max_messages: int = 8
    rate_limit_active_order_margin: int = 4
    rate_limit_global_max_llm_calls: int = 120
    rate_limit_max_queued_per_session: int = 4

    # --- Freno de emergencia y de bucles: siempre activo, aunque los límites de frecuencia estén apagados ---
    # En pausa no se contesta nada (sin IA ni envío) y esos mensajes no se contestan después.
    respuestas_pausadas: bool = False
    # Más de `freno_mensajes` mensajes de una conversación en `freno_minutos` minutos: se la silencia y se avisa.
    freno_mensajes: int = Field(default=15, ge=1)
    freno_minutos: float = Field(default=3, gt=0)
    # Una conversación silenciada vuelve a responder sola tras tantos minutos sin mensajes (salvo «siempre»).
    freno_reanudar_minutos: float = Field(default=60, gt=0)
    # Silencia la conversación cuando hay indicios de que del otro lado escribe un bot.
    deteccion_bots_enabled: bool = True

    # --- Propuestas de expiración y retención (purga automática desactivada por defecto) ---
    retention_expiration_enabled: bool = False
    session_options_ttl_seconds: int = 3600
    session_confirmation_ttl_seconds: int = 7200
    session_pending_order_ttl_seconds: int = 86400
    session_idle_ttl_seconds: int = 15552000  # 180 días
    session_uncertain_reconciliation_ttl_seconds: int = 2592000  # 30 días
    session_retention_days: int = 30
    retention_purge_enabled: bool = False
    retention_purge_interval_seconds: int = 3600

    # Adaptadores de mensajes privados. No habilitan envíos por sí solos.
    meta_instagram_enabled: bool = False
    meta_messenger_enabled: bool = False
    meta_send_enabled: bool = False
    # Comentarios públicos de Instagram: palabras clave → mensaje privado. Requiere Instagram habilitado.
    meta_comentarios_enabled: bool = False
    # Clave inicial del panel (mínimo 32 caracteres). Vacía = 404 si no hay usuarios activos.
    admin_token: SecretStr = SecretStr('')
    # Firma de sesiones del panel. Vacía = clave aleatoria por arranque.
    admin_session_secret: SecretStr = SecretStr("")
    meta_comentarios_ventana_horas: float = Field(default=144, gt=0)  # Meta admite 7 días; margen de 1
    # Detecta comentarios sospechosos y los manda por Telegram con botones (ocultar / eliminar / falsa alarma).
    # Nunca actúa por su cuenta. Requiere Telegram y la dirección pública del servicio.
    meta_moderacion_enabled: bool = False
    # Vincula cada publicación con programas, seminarios y eventos: la revisa una vez por día y pregunta por Telegram.
    meta_publicaciones_enabled: bool = False
    # Reglas propias: palabras extra a marcar y palabras que nunca se marcan (separadas por coma).
    moderacion_palabras_extra: str = ''
    moderacion_palabras_permitidas: str = ''
    telegram_bot_token: SecretStr = SecretStr('')
    telegram_chat_id: str = ''
    # IDs de operadores de Telegram separados por coma. Vacío = solo avisos.
    telegram_usuarios_autorizados: str = ''
    # Dirección pública del servicio, para los enlaces de las notificaciones (p. ej. https://ia.flacso.edu.uy).
    public_base_url: str = ''
    meta_graph_api_version: str = ''  # Elegir la versión habilitada para la app en Meta.
    meta_verify_token: SecretStr = SecretStr('')
    meta_instagram_account_id: str = ''
    meta_instagram_access_token: SecretStr = SecretStr('')
    meta_instagram_app_secret: SecretStr = SecretStr('')
    meta_messenger_page_id: str = ''
    meta_messenger_access_token: SecretStr = SecretStr('')
    meta_messenger_app_secret: SecretStr = SecretStr('')
    # Token con ads_read (solo lectura) para resolver el anuncio de origen de un chat. Opcional.
    meta_ads_access_token: SecretStr = SecretStr('')
    # Cuenta publicitaria («act_123» o «123») cuyos anuncios entran al barrido diario de publicaciones. Opcional.
    meta_ads_account_id: str = ''
    meta_max_body_bytes: int = Field(default=1048576, gt=0)
    meta_max_pending_events: int = Field(default=1000, gt=0)
    meta_processing_timeout_seconds: float = Field(default=180, gt=0)
    meta_review_retention_enabled: bool = False
    meta_review_retention_days: int = Field(default=7, gt=0)

    # «produccion» hace que el arranque falle ante configuraciones de prueba (ver problemas_produccion).
    entorno: Literal["desarrollo", "produccion"] = "desarrollo"

    @field_validator("telegram_usuarios_autorizados")
    @classmethod
    def validar_usuarios_telegram(cls, valor: str) -> str:
        if valor.strip() and any(not re.fullmatch(r"[1-9][0-9]*", usuario.strip()) for usuario in valor.split(",")):
            raise ValueError("Indicá IDs positivos de usuarios de Telegram, separados por coma.")
        return valor

    @field_validator("meta_ads_account_id")
    @classmethod
    def validar_cuenta_publicitaria(cls, valor: str) -> str:
        valor = valor.strip()
        if valor and not re.fullmatch(r"(act_)?[0-9]+", valor):
            raise ValueError("Indicá el ID de la cuenta publicitaria, por ejemplo act_123456789.")
        return valor if not valor or valor.startswith("act_") else f"act_{valor}"

    @property
    def operadores_telegram(self) -> frozenset[str]:
        return frozenset(usuario.strip() for usuario in self.telegram_usuarios_autorizados.split(",") if usuario.strip())

    def problemas_moderacion(self) -> list[str]:
        """Lo que hace falta para ocultar comentarios con alguien enterado. Nunca incluye valores."""
        if not self.meta_moderacion_enabled:
            return []
        problemas = []
        if not self.meta_comentarios_enabled:
            problemas.append("Para moderar hay que activar «Atender comentarios de Instagram».")
        if not (self.meta_instagram_enabled and self.meta_instagram_access_token.get_secret_value()):
            problemas.append("Para moderar hay que activar Instagram y configurar su token de acceso: sin él no se puede ocultar.")
        if not (self.telegram_bot_token.get_secret_value() and self.telegram_chat_id.strip()):
            problemas.append("Para moderar hay que configurar Telegram (token del bot y chat): ahí llegan los avisos con botones.")
        if not self.public_base_url.strip().lower().startswith("https://"):
            problemas.append("Para recibir los botones de Telegram hace falta la dirección pública del servicio (https://…).")
        return problemas

    def problemas_publicaciones(self) -> list[str]:
        """Lo que hace falta para vincular publicaciones preguntando por Telegram. Nunca incluye valores."""
        if not self.meta_publicaciones_enabled:
            return []
        problemas = []
        if not (self.meta_instagram_enabled and self.meta_instagram_access_token.get_secret_value()):
            problemas.append("Para vincular publicaciones hay que activar Instagram y configurar su token de acceso.")
        if not (self.telegram_bot_token.get_secret_value() and self.telegram_chat_id.strip()):
            problemas.append("Para vincular publicaciones hay que configurar Telegram (token del bot y chat).")
        if not self.public_base_url.strip().lower().startswith("https://"):
            problemas.append("Para recibir los botones de Telegram hace falta la dirección pública del servicio (https://…).")
        return problemas

    def problemas_produccion(self) -> list[str]:
        """Condiciones de prueba que no deben llegar a producción. Nunca incluye valores."""
        problemas = []
        if not self.gemini_api_key.get_secret_value():
            problemas.append("Falta GEMINI_API_KEY.")
        if not self.database_url or ":memory:" in self.database_url or self.database_url.startswith("sqlite"):
            problemas.append("DATABASE_URL debe apuntar a PostgreSQL, no a memoria ni SQLite.")
        if self.meta_send_enabled and not self.flacso_inquiries_token.get_secret_value():
            problemas.append("META_SEND_ENABLED=true sin FLACSO_INQUIRIES_TOKEN dejaría el registro en modo prueba.")
        if self.meta_send_enabled and not self.rate_limit_enabled:
            problemas.append("Con envíos reales hay que activar RATE_LIMIT_ENABLED.")
        return problemas


@dataclass(frozen=True)
class Editable:
    grupo: str
    tipo: Literal["secreto", "texto", "bool", "numero", "opcion"]
    opciones: tuple[str, ...] = ()
    # Presentación de tiempos: se guarda en segundos y el panel los muestra en `unidad` (singular), dividiendo por `factor`.
    factor: float = 1.0
    unidad: str = ""


# Lo único que el panel puede cambiar. Quedan fuera DATABASE_URL, ADMIN_TOKEN, ADMIN_SESSION_SECRET, ENTORNO
# y los datos institucionales (sitio, zona horaria, correo de inscripciones).
_RESPUESTAS, _GEMINI, _META, _INSTAGRAM, _FACEBOOK, _TELEGRAM, _SERVIDOR, _RETENCION, _AVANZADO, _RIESGO = (
    "Respuestas automáticas", "Gemini", "Meta: datos comunes", "Instagram", "Facebook (Messenger)", "Telegram",
    "Servidor", "Retención de datos", "Avanzado", "Zona de riesgo",
)
# Orden en que el panel muestra los grupos.
GRUPOS = (_RESPUESTAS, _INSTAGRAM, _FACEBOOK, _META, _TELEGRAM, _SERVIDOR, _GEMINI, _RETENCION, _AVANZADO, _RIESGO)
_MIN, _HORA, _DIA = {"factor": 60.0, "unidad": "minuto"}, {"factor": 3600.0, "unidad": "hora"}, {"factor": 86400.0, "unidad": "día"}
# Cambiarlas de verdad exige escribir CONFIRMAR (se valida en `ConfiguracionViva.aplicar`).
RIESGO = ("meta_send_enabled", "retention_purge_enabled", "retention_expiration_enabled", "flacso_inquiries_token")
EDITABLES: dict[str, Editable] = {
    "gemini_api_key": Editable(_GEMINI, "secreto"),
    "gemini_model": Editable(_GEMINI, "texto"),
    "gemini_fallback_model": Editable(_GEMINI, "texto"),
    "gemini_thinking_level": Editable(_GEMINI, "opcion", ("minimal", "low", "medium", "high")),
    "ia_redacta_respuestas": Editable(_GEMINI, "bool"),
    "meta_graph_api_version": Editable(_META, "texto"),
    "meta_verify_token": Editable(_SERVIDOR, "secreto"),
    "meta_instagram_enabled": Editable(_INSTAGRAM, "bool"),
    "meta_comentarios_enabled": Editable(_INSTAGRAM, "bool"),
    "meta_moderacion_enabled": Editable(_INSTAGRAM, "bool"),
    "meta_publicaciones_enabled": Editable(_INSTAGRAM, "bool"),
    "moderacion_palabras_extra": Editable(_INSTAGRAM, "texto"),
    "moderacion_palabras_permitidas": Editable(_INSTAGRAM, "texto"),
    "meta_instagram_account_id": Editable(_INSTAGRAM, "texto"),
    "meta_instagram_access_token": Editable(_INSTAGRAM, "secreto"),
    "meta_instagram_app_secret": Editable(_INSTAGRAM, "secreto"),
    "meta_messenger_enabled": Editable(_FACEBOOK, "bool"),
    "meta_messenger_page_id": Editable(_FACEBOOK, "texto"),
    "meta_messenger_access_token": Editable(_FACEBOOK, "secreto"),
    "meta_messenger_app_secret": Editable(_FACEBOOK, "secreto"),
    "meta_ads_access_token": Editable(_META, "secreto"),
    "meta_ads_account_id": Editable(_META, "texto"),
    "telegram_bot_token": Editable(_TELEGRAM, "secreto"),
    "telegram_chat_id": Editable(_TELEGRAM, "texto"),
    "telegram_usuarios_autorizados": Editable(_TELEGRAM, "texto"),
    "public_base_url": Editable(_SERVIDOR, "texto"),
    "respuestas_pausadas": Editable(_RESPUESTAS, "bool"),
    "rate_limit_enabled": Editable(_RESPUESTAS, "bool"),
    "rate_limit_max_messages": Editable(_RESPUESTAS, "numero"),
    "rate_limit_window_seconds": Editable(_RESPUESTAS, "numero", **_MIN),
    "freno_mensajes": Editable(_RESPUESTAS, "numero"),
    "freno_minutos": Editable(_RESPUESTAS, "numero", unidad="minuto"),
    "freno_reanudar_minutos": Editable(_RESPUESTAS, "numero", unidad="minuto"),
    "deteccion_bots_enabled": Editable(_RESPUESTAS, "bool"),
    "meta_review_retention_enabled": Editable(_RETENCION, "bool"),
    "meta_review_retention_days": Editable(_RETENCION, "numero", unidad="día"),
    "session_retention_days": Editable(_RETENCION, "numero", unidad="día"),
    "rate_limit_active_order_margin": Editable(_AVANZADO, "numero"),
    "rate_limit_global_max_llm_calls": Editable(_AVANZADO, "numero"),
    "rate_limit_max_queued_per_session": Editable(_AVANZADO, "numero"),
    "session_options_ttl_seconds": Editable(_AVANZADO, "numero", **_MIN),
    "session_confirmation_ttl_seconds": Editable(_AVANZADO, "numero", **_MIN),
    "session_pending_order_ttl_seconds": Editable(_AVANZADO, "numero", **_HORA),
    "session_idle_ttl_seconds": Editable(_AVANZADO, "numero", **_DIA),
    "session_uncertain_reconciliation_ttl_seconds": Editable(_AVANZADO, "numero", **_DIA),
    "retention_purge_interval_seconds": Editable(_AVANZADO, "numero", **_MIN),
    "meta_comentarios_ventana_horas": Editable(_AVANZADO, "numero", unidad="hora"),
    "meta_max_pending_events": Editable(_AVANZADO, "numero"),
    "meta_processing_timeout_seconds": Editable(_AVANZADO, "numero", **_MIN),
    "meta_send_enabled": Editable(_RIESGO, "bool"),
    "retention_purge_enabled": Editable(_RIESGO, "bool"),
    "retention_expiration_enabled": Editable(_RIESGO, "bool"),
    "flacso_inquiries_token": Editable(_RIESGO, "secreto"),
}


def _num(x: float) -> str:
    """Sin notación científica; hasta 3 decimales. Lanza ValueError si no es un número finito."""
    if not math.isfinite(x):
        raise ValueError("no finito")
    return str(int(x)) if float(x).is_integer() else f"{x:.3f}".rstrip("0").rstrip(".")


def a_pantalla(variable: str, valor: str) -> str:
    """Un número guardado en segundos, en la unidad con que lo muestra el panel (minutos, horas, días)."""
    e = EDITABLES[variable]
    try:
        return _num(round(float(valor) / e.factor, 3)) if e.tipo == "numero" else valor
    except ValueError:
        return valor


def a_guardable(variable: str, texto: str) -> str:
    """Lo escrito en el panel, de vuelta en segundos. Si no es un número queda igual: lo valida el ajuste."""
    e = EDITABLES[variable]
    if e.tipo != "numero":
        return texto
    try:
        return _num(round(float(texto.replace(",", ".")) * e.factor, 3))
    except ValueError:
        # nan e inf son «números» para float(): se vacían para que el ajuste los rechace.
        return "" if texto.strip().lower().lstrip("+-") in ("nan", "inf", "infinity") else texto


def valor_visible(settings: Settings, variable: str) -> str:
    """Valor como texto, salvo los secretos: de esos solo se dice si están configurados."""
    valor = getattr(settings, variable)
    secreto = isinstance(valor, SecretStr) or EDITABLES.get(variable, Editable("", "texto")).tipo == "secreto"
    if secreto:
        texto = valor.get_secret_value() if isinstance(valor, SecretStr) else str(valor)
        return "configurada" if texto else "vacía"
    return str(valor).lower() if isinstance(valor, bool) else str(valor)


def con_ajustes(base: Settings, ajustes: dict[str, str]) -> Settings:
    """`base` con los valores fijados desde el panel, validados como el resto. Lanza ValidationError."""
    ajenas = set(ajustes) - set(EDITABLES)
    if ajenas:
        raise ValueError("Variables no editables: " + ", ".join(sorted(ajenas)))
    return type(base).model_validate({**base.model_dump(), **ajustes})


@lru_cache
def get_settings() -> Settings:
    return Settings()
