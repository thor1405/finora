"""In-app notifications with de-duplication."""

from __future__ import annotations

from typing import Any

from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.db.mongo import new_id, utcnow

SEVERITIES = ("info", "success", "warning", "critical")


def notify(db: Database, user_id: str, kind: str, title: str, body: str = "", *, dedupe_key: str | None = None,
           severity: str = "info", link: str | None = None, data: dict[str, Any] | None = None) -> bool:
    """Create a notification. Returns False when an identical one (same dedupe key) already exists."""
    doc = {"_id": new_id(), "user_id": user_id, "kind": kind, "title": title[:140], "body": body[:600],
           "severity": severity if severity in SEVERITIES else "info", "link": link, "data": data or {},
           "dedupe_key": dedupe_key, "read_at": None, "created_at": utcnow()}
    try:
        db.notifications.insert_one(doc)
    except DuplicateKeyError:
        return False
    return True


def public(n: dict[str, Any]) -> dict[str, Any]:
    return {"id": n["_id"], "kind": n["kind"], "title": n["title"], "body": n["body"], "severity": n["severity"],
            "link": n.get("link"), "data": n.get("data") or {}, "read": n.get("read_at") is not None, "created_at": n["created_at"]}


def list_for(db: Database, user_id: str, unread_only: bool = False, limit: int = 50) -> dict[str, Any]:
    f: dict[str, Any] = {"user_id": user_id}
    if unread_only:
        f["read_at"] = None
    items = [public(n) for n in db.notifications.find(f).sort("created_at", -1).limit(min(limit, 200))]
    return {"items": items, "unread": db.notifications.count_documents({"user_id": user_id, "read_at": None})}


def mark_read(db: Database, user_id: str, ids: list[str] | None = None) -> int:
    f: dict[str, Any] = {"user_id": user_id, "read_at": None}
    if ids:
        f["_id"] = {"$in": ids}
    return db.notifications.update_many(f, {"$set": {"read_at": utcnow()}}).modified_count


def delete(db: Database, user_id: str, nid: str) -> None:
    db.notifications.delete_one({"_id": nid, "user_id": user_id})
