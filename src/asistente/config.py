from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"

    # Vacío = sesiones en memoria (se pierden al reiniciar). Producción:
    # postgresql+asyncpg://usuario:clave@host:5432/asistente
    database_url: str = ""

    wordpress_base_url: str = "https://flacso.edu.uy"
    timezone: str = "America/Montevideo"
    inscripciones_email: str = ""

    max_tool_rounds: int = 5
    history_max_messages: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()
