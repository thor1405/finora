"""Financial memory: things you tell FINORA to remember ("I'm paid on the 1st",
"saving for Goa in March"). Stored encrypted; used by the copilot as context.
Only you create memories. FINORA never stores memories by itself."""

from __future__ import annotations

from typing import Any

from pymongo.database import Database

from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import AppError
from app.db.mongo import new_id, utcnow

KINDS = ("fact", "preference", "plan", "reminder")


def public(m: dict[str, Any]) -> dict[str, Any]:
    return {"id": m["_id"], "text": decrypt_str(m["text"]), "kind": m["kind"], "pinned": m.get("pinned", False),
            "created_at": m["created_at"], "updated_at": m.get("updated_at")}


def list_memories(db: Database, uid: str) -> list[dict[str, Any]]:
    return [public(m) for m in db.memories.find({"user_id": uid}).sort([("pinned", -1), ("created_at", -1)]).limit(500)]


def create(db: Database, uid: str, text: str, kind: str = "fact", pinned: bool = False) -> dict[str, Any]:
    if kind not in KINDS:
        raise AppError("invalid_kind", "Unknown memory type.", 422)
    if db.memories.count_documents({"user_id": uid}) >= 500:
        raise AppError("limit_reached", "You can keep up to 500 memories.", 422)
    doc = {"_id": new_id(), "user_id": uid, "text": encrypt_str(text.strip()), "kind": kind, "pinned": pinned, "created_at": utcnow()}
    db.memories.insert_one(doc)
    return public(doc)


def update(db: Database, uid: str, mid: str, patch: dict[str, Any]) -> dict[str, Any]:
    if not db.memories.find_one({"_id": mid, "user_id": uid}):
        raise AppError("not_found", "Memory not found.", 404)
    sets: dict[str, Any] = {"updated_at": utcnow()}
    if "text" in patch:
        sets["text"] = encrypt_str(patch["text"].strip())
    for k in ("kind", "pinned"):
        if k in patch:
            sets[k] = patch[k]
    db.memories.update_one({"_id": mid}, {"$set": sets})
    return public(db.memories.find_one({"_id": mid}))


def delete(db: Database, uid: str, mid: str) -> None:
    db.memories.delete_one({"_id": mid, "user_id": uid})
