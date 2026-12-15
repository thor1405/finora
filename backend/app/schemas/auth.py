"""Request/response schemas for identity, sessions and account management."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.money import SUPPORTED_CURRENCIES


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegisterRequest(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    full_name: str | None = Field(default=None, max_length=120)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class LoginRequest(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=12)
    recovery_code: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class PreferencesOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    base_currency: str
    locale: str
    timezone: str
    theme: str
    motion_mode: str
    onboarding_completed: bool
    ai_external_processing_consent: bool
    dashboard_layout: dict | None = None


class PreferencesUpdate(StrictModel):
    base_currency: str | None = Field(default=None, min_length=3, max_length=3)
    locale: str | None = Field(default=None, max_length=16, pattern=r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$")
    timezone: str | None = Field(default=None, max_length=64)
    theme: Literal["light", "dark", "system"] | None = None
    motion_mode: Literal["cinematic", "balanced", "minimal"] | None = None
    onboarding_completed: bool | None = None
    ai_external_processing_consent: bool | None = None
    dashboard_layout: dict | None = None
    autopilot: dict | None = None
    notifications: dict | None = None
    emergency_fund_months: int | None = Field(default=None, ge=1, le=24)
    fi_multiple: int | None = Field(default=None, ge=10, le=50)

    @field_validator("base_currency")
    @classmethod
    def _currency(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.upper()
        if v not in SUPPORTED_CURRENCIES:
            raise ValueError("Unsupported currency")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is None:
            return v
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown time zone") from exc
        return v


class UserOut(BaseModel):

    id: str
    email: str
    full_name: str | None
    role: str
    is_demo: bool
    totp_enabled: bool
    created_at: datetime
    last_login_at: datetime | None
    preferences: PreferencesOut | None


class SessionOut(BaseModel):
    id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip_address: str | None
    user_agent: str | None
    current: bool


class ProfileUpdate(StrictModel):
    full_name: str | None = Field(default=None, max_length=120)


class PasswordChangeRequest(StrictModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ReauthRequest(StrictModel):
    """Re-authentication for sensitive operations."""

    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=12)


class DeleteAccountRequest(ReauthRequest):
    confirm: Literal["DELETE MY ACCOUNT"]


class TotpSetupOut(BaseModel):
    secret: str
    provisioning_uri: str


class TotpCodeRequest(StrictModel):
    code: str = Field(min_length=6, max_length=12)


class RecoveryCodesOut(BaseModel):
    recovery_codes: list[str]


class AuditLogOut(BaseModel):

    id: str
    action: str
    entity_type: str | None
    entity_id: str | None
    ip_address: str | None
    user_agent: str | None
    details: dict | None
    created_at: datetime


class PasswordPolicyOut(BaseModel):
    min_length: int
