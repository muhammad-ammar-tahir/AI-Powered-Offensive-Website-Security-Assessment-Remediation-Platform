import os
import re
from functools import lru_cache
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env" if os.environ.get("APP_ENV", "development") == "development" else None,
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

    LOCAL_REPORT_WORKER: bool = False
    CELERY_BROKER_URL: str | None = Field(default=None, repr=False)
    CELERY_RESULT_BACKEND: str | None = Field(default=None, repr=False)

    SESSION_COOKIE_NAME: str = "session"
    SESSION_MAX_AGE_SECONDS: int = 86400
    CSRF_COOKIE_NAME: str = "csrf"
    CSRF_HEADER_NAME: str = "X-CSRF-Token"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    TRUSTED_PROXIES: str = ""

    AI_INSTALLATION_KEY_FILE: str = "/run/secrets/aegis_ai_key"
    AI_GEMINI_MODEL: str = ""
    AI_GROQ_MODEL: str = ""
    AI_OPENROUTER_MODEL: str = ""
    AI_OLLAMA_MODEL: str = ""
    AI_PROVIDER: str = ""
    AI_API_KEY: str = Field(default="", repr=False)
    SUPERVISOR_URL: str = "http://127.0.0.1:9000"
    # No implicit host-firewall route from a container or a development process.
    FIREWALL_URL: str = ""
    FIREWALL_AUTH_SECRET: str = Field(
        default="", pattern=r"^([0-9a-f]{64})?$", repr=False,
    )
    SERVICE_AUTH_SECRET: str = Field(
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-f]{64}$",
        repr=False,
    )
    ALLOWED_SCANNER_IMAGES: str = "scanner-base:latest,busybox:latest,curlimages/curl:latest"
    DEFAULT_SCANNER_IMAGE: str = "scanner-base:latest"

    LOCAL_AI_FIXTURE: bool = False

    @property
    def local_only(self) -> bool:
        return self.LOCAL_REPORT_WORKER or self.APP_ENV not in {"development", "test"}

    @model_validator(mode="after")
    def production_credentials(self) -> Self:
        if self.APP_ENV in {"development", "test"}:
            return self
        # Only the isolated report consumer has no signing key. app.main also
        # requires the signing key independently of this process flag.
        if self.APP_SECRET_KEY or os.environ.get("AEGIS_REPORTS_ONLY") != "1":
            if not re.fullmatch("[0-9a-f]{64}", self.APP_SECRET_KEY):
                raise ValueError("Invalid APP_SECRET_KEY")
            if self.APP_SECRET_KEY == self.SERVICE_AUTH_SECRET:
                raise ValueError("Application and service credentials must differ")
        for value, protocols in (
            (self.DATABASE_URL, {"postgresql+psycopg"}),
            (self.REDIS_URL, {"redis", "rediss"}),
            (self.CELERY_BROKER_URL, {"redis", "rediss"}),
            (self.CELERY_RESULT_BACKEND, {"redis", "rediss"}),
        ):
            if value is None:
                continue
            address = urlsplit(value)
            if (address.scheme not in protocols or not address.hostname
                    or not address.password or address.port == 0):
                raise ValueError("Authenticated database and queue endpoints required")
        if "SUPERVISOR_URL" not in self.model_fields_set:
            self.SUPERVISOR_URL = ""
        return self

    @model_validator(mode="after")
    def separate_management_credentials(self) -> Self:
        if self.FIREWALL_AUTH_SECRET and self.FIREWALL_AUTH_SECRET in {
            self.SERVICE_AUTH_SECRET, self.APP_SECRET_KEY,
        }:
            raise ValueError("Firewall credentials must be independent")
        return self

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

