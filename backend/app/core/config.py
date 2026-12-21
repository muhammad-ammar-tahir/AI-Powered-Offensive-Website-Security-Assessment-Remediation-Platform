import os
from functools import lru_cache
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=None if os.environ.get("APP_ENV") == "test" else ".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    APP_NAME: str = "AI Security Assessment Platform"
    APP_ENV: str = "development"
    APP_VERSION: str = "0.1.0"
    APP_SECRET_KEY: str = Field(default="", repr=False)

    DATABASE_URL: str = Field(min_length=1, repr=False)
    REDIS_URL: str = Field(default="redis://localhost:6379/0", repr=False)

    CELERY_BROKER_URL: str | None = Field(default=None, repr=False)
    CELERY_RESULT_BACKEND: str | None = Field(default=None, repr=False)

    SESSION_COOKIE_NAME: str = "session"
    SESSION_MAX_AGE_SECONDS: int = 86400
    CSRF_COOKIE_NAME: str = "csrf"
    CSRF_HEADER_NAME: str = "X-CSRF-Token"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    TRUSTED_PROXIES: str = ""

    AI_PROVIDER: str = ""
    AI_API_KEY: str = Field(default="", repr=False)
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

    @model_validator(mode="after")
    def separate_queue_defaults(self) -> Self:
        """Inherit the app Redis authority, never its database, for missing URLs."""
        if not self.CELERY_BROKER_URL or not self.CELERY_RESULT_BACKEND:
            url = urlsplit(self.REDIS_URL)
            if url.scheme not in {"redis", "rediss"} or url.query or url.fragment:
                raise ValueError("Set explicit Celery URLs for nonstandard Redis connections")
            if not self.CELERY_BROKER_URL:
                self.CELERY_BROKER_URL = url._replace(path="/1").geturl()
            if not self.CELERY_RESULT_BACKEND:
                self.CELERY_RESULT_BACKEND = url._replace(path="/2").geturl()
        return self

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

