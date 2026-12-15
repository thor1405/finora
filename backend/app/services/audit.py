"""Audit logging service (append-only collection ``audit_logs``)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from pymongo.client_session import ClientSession
from pymongo.database import Database

from app.core.request_context import ClientInfo
from app.db.mongo import new_id, utcnow

# Keys that must never land in an audit record, even by accident.
_FORBIDDEN_KEYS = {"password", "new_password", "current_password", "totp_code", "token", "secret", "code", "notes"}


def record(
    db: Database,
    action: str,
    *,
    user_id: str | None,
    client: ClientInfo | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
    session: ClientSession | None = None,
) -> dict[str, Any]:
    safe = {k: v for k, v in (details or {}).items() if k.lower() not in _FORBIDDEN_KEYS} or None
    entry = {
        "_id": new_id(),
        "user_id": user_id,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "ip_address": client.ip if client else None,
        "user_agent": client.user_agent if client else None,
        "details": safe,
        "created_at": utcnow(),
    }
    db.audit_logs.insert_one(entry, session=session)
    return entry


def purge_expired(db: Database, retention_days: int) -> int:
    cutoff = utcnow() - timedelta(days=retention_days)
    return db.audit_logs.delete_many({"created_at": {"$lt": cutoff}}).deleted_count
