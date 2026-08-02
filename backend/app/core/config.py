"""
Centralized application configuration.

Only deployment-specific values live here (app identity, DB connection,
authentication, encryption, logging).

LLM configuration is NOT stored here. LLM providers/models are platform
resources stored in the application database (LLMConnection entities).
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Application
    # ------------------------------------------------------------------
    app_name: str = Field(default="Inquire API", alias="APP_NAME")

    environment: Literal[
        "development",
        "staging",
        "production",
    ] = Field(default="development", alias="ENVIRONMENT")

    # ------------------------------------------------------------------
    # Platform Metadata Database
    # ------------------------------------------------------------------
    database_url: str = Field(..., alias="DATABASE_URL")

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------
    jwt_secret: str = Field(..., min_length=32, alias="JWT_SECRET")

    jwt_algorithm: str = Field(
        default="HS256",
        alias="JWT_ALGORITHM",
    )

    access_token_expire_minutes: int = Field(
        default=30,
        alias="ACCESS_TOKEN_EXPIRE_MINUTES",
    )

    # ------------------------------------------------------------------
    # Encryption
    # ------------------------------------------------------------------
    encryption_key: str = Field(
        ...,
        min_length=32,
        alias="ENCRYPTION_KEY",
    )

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------
    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = Field(default="INFO", alias="LOG_LEVEL")

    # ------------------------------------------------------------------
    # CORS
    # ------------------------------------------------------------------
    # The frontend authenticates with a Bearer token in the Authorization
    # header, not cookies, so credentials mode is never needed here.
    cors_origins: list[str] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173"],
        alias="CORS_ORIGINS",
    )

    # ------------------------------------------------------------------
    # Initial superuser bootstrap
    # ------------------------------------------------------------------
    # Only used on startup if no superuser exists yet in the database;
    # becomes permanently inert for a deployment once one does. See
    # app.core.bootstrap.bootstrap_first_superuser.
    first_superuser_email: str | None = Field(default=None, alias="FIRST_SUPERUSER_EMAIL")

    first_superuser_password: str | None = Field(default=None, alias="FIRST_SUPERUSER_PASSWORD")

    first_superuser_name: str | None = Field(default=None, alias="FIRST_SUPERUSER_NAME")

    # ------------------------------------------------------------------
    # SQL Runtime
    # ------------------------------------------------------------------
    execution_timeout_seconds: int = Field(
        default=30,
        alias="EXECUTION_TIMEOUT_SECONDS",
        description="Maximum wall-clock seconds a single SQL execution is allowed to run.",
    )

    max_execution_rows: int = Field(
        default=1000,
        alias="MAX_EXECUTION_ROWS",
        description="Hard cap on rows returned per SELECT execution. Prevents accidental full-table fetches.",
    )

    confirmation_token_ttl_seconds: int = Field(
        default=300,
        alias="CONFIRMATION_TOKEN_TTL_SECONDS",
        description=(
            "How long a confirmation challenge for a destructive statement stays "
            "valid. Long enough to read the SQL and decide; short enough that a "
            "token left in a log or a browser tab is inert by the time anyone "
            "finds it."
        ),
    )

    # ------------------------------------------------------------------
    # Self-correction
    # ------------------------------------------------------------------
    sql_repair_enabled: bool = Field(
        default=True,
        alias="SQL_REPAIR_ENABLED",
        description=(
            "Whether a SELECT rejected by the database is sent back to the model "
            "with the error for one corrected attempt. Applies to SELECT only -- "
            "see OrchestrationService._is_repairable for why writes are excluded."
        ),
    )

    sql_repair_max_attempts: int = Field(
        default=1,
        ge=0,
        le=2,
        alias="SQL_REPAIR_MAX_ATTEMPTS",
        description=(
            "How many corrected attempts a single failing SELECT may make. Each "
            "one costs another LLM call and another execution, so this is capped "
            "low deliberately: 0 disables repair as surely as the flag above."
        ),
    )

    # ------------------------------------------------------------------
    # Convenience Properties
    # ------------------------------------------------------------------
    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def is_staging(self) -> bool:
        return self.environment == "staging"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """
    Return a cached Settings instance.

    The settings are loaded and validated only once during the application's
    lifetime.
    """
    return Settings()


settings = get_settings()