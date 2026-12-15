"""User document helpers (encryption of sensitive fields, defaults, output shape)."""

from __future__ import annotations

from typing import Any

from app.core.crypto import decrypt_str, encrypt_str

DEFAULT_PREFERENCES: dict[str, Any] = {
    "base_currency": "INR",
    "locale": "en-IN",
    "timezone": "Asia/Kolkata",
    "theme": "system",
    "motion_mode": "balanced",
    "onboarding_completed": False,
    "ai_external_processing_consent": False,
    "dashboard_layout": None,
    "autopilot": {
        "enabled": False,
        "daily_briefing": True,
        "weekly_review": True,
        "monthly_report": True,
        "cash_shortage_alerts": True,
        "allow_agent_proposals": True,
    },
    "notifications": {"in_app": True, "push": False},
    "emergency_fund_months": 6,
    "fi_multiple": 25,
}

ENCRYPTED_USER_FIELDS = ("full_name", "totp_secret")


def enc(value: str | None) -> str | None:
    return None if value is None else encrypt_str(value)


def dec(value: str | None) -> str | None:
    return None if value is None else decrypt_str(value)


def preferences(user: dict[str, Any]) -> dict[str, Any]:
    prefs = {**DEFAULT_PREFERENCES, **(user.get("preferences") or {})}
    prefs["autopilot"] = {**DEFAULT_PREFERENCES["autopilot"], **(prefs.get("autopilot") or {})}
    return prefs


def base_currency(user: dict[str, Any]) -> str:
    return preferences(user)["base_currency"]


def user_out(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": user["_id"],
        "email": user["email"],
        "full_name": dec(user.get("full_name")),
        "role": user.get("role", "user"),
        "is_demo": user.get("is_demo", False),
        "totp_enabled": user.get("totp_enabled", False),
        "created_at": user["created_at"],
        "last_login_at": user.get("last_login_at"),
        "preferences": preferences(user),
    }
