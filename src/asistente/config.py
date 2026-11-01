from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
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
    # Vacío = modo prueba: el proceso de precios no registra nada ni manda correos.
    flacso_inquiries_token: str = ""

    max_tool_rounds: int = 5
    history_max_messages: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()
