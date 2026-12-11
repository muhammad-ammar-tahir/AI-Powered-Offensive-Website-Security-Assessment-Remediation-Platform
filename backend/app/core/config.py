from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "AI Security Assessment Platform"
    APP_ENV: str = "development"
    APP_VERSION: str = "0.1.0"
    APP_SECRET_KEY: str = "change-me-in-production"

    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/aegis"
    REDIS_URL: str = "redis://localhost:6379/0"

    SESSION_COOKIE_NAME: str = "session"
    SESSION_MAX_AGE_SECONDS: int = 86400
    CSRF_COOKIE_NAME: str = "csrf"
    CSRF_HEADER_NAME: str = "X-CSRF-Token"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    AI_PROVIDER: str = ""
    AI_API_KEY: str = ""
    SUPERVISOR_URL: str = "http://127.0.0.1:9000"
    FIREWALL_URL: str = "http://127.0.0.1:9100"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS_ORIGINS into a cleaned list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

