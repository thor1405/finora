"""Application configuration.

All secrets come from environment variables (or a local, git-ignored ``.env``).
Nothing sensitive is hardcoded. Run ``python -m app.cli generate-secrets`` to
create a development ``.env`` with freshly generated keys.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FINORA_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Runtime -----------------------------------------------------------
    environment: Literal["development", "test", "production"] = "development"
    app_name: str = "FINORA"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # --- Database ----------------------------------------------------------
    # MongoDB Atlas (mongodb+srv://...) in production; a local replica set in
    # development (multi-document transactions require a replica set).
    mongodb_uri: str = Field(default="mongodb://127.0.0.1:27017/?directConnection=true", repr=False)
    mongodb_db: str = "finora"
    mongodb_timeout_ms: int = 8000
    redis_url: str | None = None

    # --- Secrets (required) ------------------------------------------------
    # Comma-separated Fernet keys. The first key encrypts; all keys decrypt
    # (enables key rotation without downtime).
    encryption_keys: str = Field(default="", repr=False)
    # Pepper mixed into session-token hashes so a leaked DB alone cannot be
    # used to forge session lookups.
    session_secret: str = Field(default="", repr=False)

    # --- Sessions & cookies --------------------------------------------------
    session_cookie_name: str = "finora_session"
    csrf_cookie_name: str = "finora_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    session_ttl_hours: int = 24 * 14
    session_idle_timeout_hours: int = 24 * 3
    cookie_secure: bool = False  # force True in production (validated below)
    cookie_domain: str | None = None

    # --- Security --------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    trusted_proxy_count: int = 0
    rate_limit_enabled: bool = True
    login_rate_limit: str = "10/300"  # attempts / seconds, per IP and per email
    register_rate_limit: str = "5/3600"
    password_min_length: int = 12
    totp_issuer: str = "FINORA"

    # --- Data retention ----------------------------------------------------------
    audit_log_retention_days: int = 365
    revoked_session_retention_days: int = 30

    # --- AI providers (all optional; local deterministic engines always work) ---
    # "none" | "anthropic" | "openai_compatible" (e.g. a local Ollama endpoint)
    llm_provider: str = "none"
    llm_api_key: str = Field(default="", repr=False)
    llm_model: str = ""
    llm_base_url: str = ""
    # Reserved for server speech-to-text (not implemented; voice uses browser speech recognition). Keep "none".
    stt_provider: str = "none"
    # OCR: "auto" uses Tesseract when the binary + pytesseract are installed.
    ocr_provider: str = "auto"

    # --- Exchange rates ------------------------------------------------------------
    # Free ECB reference rates; set empty to disable network fetches entirely.
    fx_provider_url: str = "https://api.frankfurter.dev/v1"

    # --- Background automation -------------------------------------------------------
    scheduler_enabled: bool = True
    scheduler_interval_seconds: int = 900

    # --- Uploads -----------------------------------------------------------------------
    max_upload_mb: int = 10

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip().startswith("["):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _validate_secrets(self) -> Settings:
        missing = [
            name
            for name, value in (
                ("FINORA_ENCRYPTION_KEYS", self.encryption_keys),
                ("FINORA_SESSION_SECRET", self.session_secret),
            )
            if not value
        ]
        if missing:
            raise ValueError(
                f"Missing required secret(s): {', '.join(missing)}. "
                "Run `python -m app.cli generate-secrets` to create a local .env."
            )
        if len(self.session_secret) < 32:
            raise ValueError("FINORA_SESSION_SECRET must be at least 32 characters.")
        if "<db_password>" in self.mongodb_uri:
            raise ValueError("FINORA_MONGODB_URI still contains the <db_password> placeholder. Put your Atlas password in .env.")
        if self.environment == "production" and not self.cookie_secure:
            raise ValueError("FINORA_COOKIE_SECURE must be true in production (HTTPS only).")
        return self

    @property
    def encryption_key_list(self) -> list[str]:
        return [k.strip() for k in self.encryption_keys.split(",") if k.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
