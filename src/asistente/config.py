from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Enmascarada: no aparece en repr(), errores ni logs. El valor real, con get_secret_value().
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    # Modelo de respaldo (otra cuota) para cuando el principal no está disponible. Vacío = sin respaldo.
    gemini_fallback_model: str = ""
    gemini_thinking_level: Literal["minimal", "low", "medium", "high"] = "minimal"

    # Vacío = sesiones en memoria (se pierden al reiniciar). Producción:
    # postgresql+asyncpg://usuario:clave@host:5432/asistente
    database_url: str = ""

    wordpress_base_url: str = "https://flacso.edu.uy"
    timezone: str = "America/Montevideo"
    inscripciones_email: str = ""

    # Token del puente de consultas del plugin (FLACSO_METABOT_INQUIRY_TOKEN en wp-config.php).
    # Vacío = modo prueba: el proceso de más información no registra nada ni manda correos.
    flacso_inquiries_token: str = ""

    history_max_messages: int = 30

    # --- Propuestas de límite por persona y capacidad global (pendientes de definición final) ---
    rate_limit_enabled: bool = False
    rate_limit_window_seconds: float = 60.0
    rate_limit_max_messages: int = 8
    rate_limit_active_order_margin: int = 4
    rate_limit_global_max_llm_calls: int = 120
    rate_limit_max_queued_per_session: int = 4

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
    # Clave del panel /admin/palabras (mínimo 32 caracteres). Vacía = el panel no existe (404).
    admin_token: SecretStr = SecretStr('')
    meta_comentarios_ventana_horas: float = Field(default=144, gt=0)  # Meta admite 7 días; margen de 1
    meta_graph_api_version: str = ''  # Elegir la versión habilitada para la app en Meta.
    meta_verify_token: SecretStr = SecretStr('')
    meta_instagram_account_id: str = ''
    meta_instagram_access_token: SecretStr = SecretStr('')
    meta_instagram_app_secret: SecretStr = SecretStr('')
    meta_messenger_page_id: str = ''
    meta_messenger_access_token: SecretStr = SecretStr('')
    meta_messenger_app_secret: SecretStr = SecretStr('')
    meta_max_body_bytes: int = Field(default=1048576, gt=0)
    meta_max_pending_events: int = Field(default=1000, gt=0)
    meta_processing_timeout_seconds: float = Field(default=180, gt=0)

    # «produccion» hace que el arranque falle ante configuraciones de prueba (ver problemas_produccion).
    entorno: Literal["desarrollo", "produccion"] = "desarrollo"

    def problemas_produccion(self) -> list[str]:
        """Condiciones de prueba que no deben llegar a producción. Nunca incluye valores."""
        problemas = []
        if not self.gemini_api_key.get_secret_value():
            problemas.append("Falta GEMINI_API_KEY.")
        if not self.database_url or ":memory:" in self.database_url or self.database_url.startswith("sqlite"):
            problemas.append("DATABASE_URL debe apuntar a PostgreSQL, no a memoria ni SQLite.")
        if self.meta_send_enabled and not self.flacso_inquiries_token:
            problemas.append("META_SEND_ENABLED=true sin FLACSO_INQUIRIES_TOKEN dejaría el registro en modo prueba.")
        if self.meta_send_enabled and not self.rate_limit_enabled:
            problemas.append("Con envíos reales hay que activar RATE_LIMIT_ENABLED.")
        return problemas


@lru_cache
def get_settings() -> Settings:
    return Settings()
