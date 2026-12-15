from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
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
    TRUSTED_PROXIES: str = ""

    AI_PROVIDER: str = ""
    AI_API_KEY: str = ""
    SUPERVISOR_URL: str = "http://127.0.0.1:9000"
    FIREWALL_URL: str = "http://127.0.0.1:9100"
    SERVICE_AUTH_SECRET: str = Field(
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-f]{64}$",
        repr=False,
    )
    ALLOWED_SCANNER_IMAGES: str = "scanner-base:latest,busybox:latest,curlimages/curl:latest"
    DEFAULT_SCANNER_IMAGE: str = "scanner-base:latest"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS_ORIGINS into a cleaned list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


    @property
    def allowed_scanner_images_set(self) -> frozenset[str]:
        return frozenset(
            item.strip() for item in self.ALLOWED_SCANNER_IMAGES.split(",") if item.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

