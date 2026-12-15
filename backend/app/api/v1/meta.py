"""Health checks and public reference data."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import Db
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.money import SUPPORTED_CURRENCIES

router = APIRouter(tags=["meta"])


@router.get("/health")
def health(db: Db) -> dict[str, str]:
    try:
        db.command("ping")
    except Exception as exc:  # pragma: no cover - depends on infrastructure
        raise AppError("database_unavailable", "Database is not reachable.", 503) from exc
    return {"status": "ok", "database": "ok"}


@router.get("/meta/currencies")
def currencies() -> list[dict[str, object]]:
    return [
        {"code": c.code, "exponent": c.exponent, "symbol": c.symbol, "name": c.name}
        for c in SUPPORTED_CURRENCIES.values()
    ]


@router.get("/meta/password-policy")
def password_policy() -> dict[str, int]:
    return {"min_length": get_settings().password_min_length}
