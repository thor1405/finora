"""Encrypted document vault (receipts, statements, warranties, tax and insurance papers).

Envelope encryption: each file gets its own random Fernet data key; the file is
encrypted with it and stored in GridFS (bucket ``vault``); the data key is
itself encrypted ("wrapped") with the application keys. Rotating application
keys therefore only re-wraps small keys (``python -m app.cli rotate-keys``).

Only an allow-list of file types is accepted, detected from the file's magic
bytes rather than the client-supplied name or content type.
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from typing import Any

import gridfs
from cryptography.fernet import Fernet
from pymongo.database import Database

from app.core.config import get_settings
from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import AppError
from app.db.mongo import new_id, utcnow

DOC_KINDS = ("receipt", "invoice", "statement", "warranty", "tax", "insurance", "salary_slip", "other")

_SIGNATURES: tuple[tuple[bytes, str, str], ...] = (
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
)


def sniff(content: bytes, filename: str) -> tuple[str, str]:
    for magic, ctype, ext in _SIGNATURES:
        if content.startswith(magic):
            return ctype, ext
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp", "webp"
    lower = filename.lower()
    if lower.endswith((".csv", ".txt", ".eml")):
        try:
            content[:65536].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AppError("unsupported_file", "Text files must be UTF-8.", 415) from exc
        if lower.endswith(".eml"):
            return "message/rfc822", "eml"
        return ("text/csv", "csv") if lower.endswith(".csv") else ("text/plain", "txt")
    raise AppError("unsupported_file", "Only PDF, PNG, JPEG, WebP, CSV, TXT and EML files are accepted.", 415)


def _bucket(db: Database) -> gridfs.GridFSBucket:
    return gridfs.GridFSBucket(db, bucket_name="vault")


def store(db: Database, user_id: str, filename: str, content: bytes, *, kind: str = "other", tags: list[str] | None = None,
          expires_on: str | None = None, transaction_id: str | None = None, note: str | None = None) -> dict[str, Any]:
    if kind not in DOC_KINDS:
        raise AppError("invalid_kind", f"Document kind must be one of: {', '.join(DOC_KINDS)}.", 422)
    if len(content) > get_settings().max_upload_mb * 1024 * 1024:
        raise AppError("file_too_large", f"Files must be under {get_settings().max_upload_mb} MB.", 413)
    if transaction_id and not db.transactions.find_one({"_id": transaction_id, "user_id": user_id}, {"_id": 1}):
        raise AppError("not_found", "Transaction not found.", 404)
    ctype, ext = sniff(content, filename)
    digest = hashlib.sha256(content).hexdigest()
    dup = db.documents.find_one({"user_id": user_id, "sha256": digest})
    if dup:
        return {**dup, "_duplicate": True}
    data_key = Fernet.generate_key()
    ciphertext = Fernet(data_key).encrypt(content)
    doc_id = new_id()
    grid_id = _bucket(db).upload_from_stream(f"{doc_id}.bin", ciphertext, metadata={"user_id": user_id, "document_id": doc_id})
    safe_name = "".join(ch for ch in filename if ch.isalnum() or ch in " ._-()")[:120] or f"document.{ext}"
    doc = {
        "_id": doc_id, "user_id": user_id, "filename": safe_name, "content_type": ctype, "size": len(content),
        "sha256": digest, "kind": kind, "tags": [t.strip().lower() for t in (tags or []) if t.strip()][:20],
        "expires_on": expires_on, "transaction_id": transaction_id, "note": note, "gridfs_id": grid_id,
        "wrapped_key": encrypt_str(data_key.decode("ascii")), "created_at": utcnow(),
    }
    db.documents.insert_one(doc)
    return doc


def read(db: Database, user_id: str, doc_id: str) -> tuple[dict[str, Any], bytes]:
    doc = get(db, user_id, doc_id)
    stream = _bucket(db).open_download_stream(doc["gridfs_id"])
    key = decrypt_str(doc["wrapped_key"]).encode("ascii")
    return doc, Fernet(key).decrypt(stream.read())


def get(db: Database, user_id: str, doc_id: str) -> dict[str, Any]:
    doc = db.documents.find_one({"_id": doc_id, "user_id": user_id})
    if not doc:
        raise AppError("not_found", "Document not found.", 404)
    return doc


def list_documents(db: Database, user_id: str, kind: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
    f: dict[str, Any] = {"user_id": user_id}
    if kind:
        f["kind"] = kind
    docs = db.documents.find(f, {"wrapped_key": 0, "gridfs_id": 0}).sort("created_at", -1).limit(500)
    out = [public(d) for d in docs]
    if q:
        ql = q.lower()
        out = [d for d in out if ql in d["filename"].lower() or any(ql in t for t in d["tags"]) or ql in (d.get("note") or "").lower()]
    return out


def public(doc: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in doc.items() if k not in ("_id", "user_id", "wrapped_key", "gridfs_id")}
    out["id"] = doc["_id"]
    return out


def update(db: Database, user_id: str, doc_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    get(db, user_id, doc_id)
    allowed = {k: v for k, v in patch.items() if k in ("kind", "tags", "expires_on", "note", "transaction_id")}
    if "kind" in allowed and allowed["kind"] not in DOC_KINDS:
        raise AppError("invalid_kind", "Unknown document kind.", 422)
    if allowed:
        db.documents.update_one({"_id": doc_id}, {"$set": allowed})
    return get(db, user_id, doc_id)


def delete(db: Database, user_id: str, doc_id: str) -> None:
    doc = get(db, user_id, doc_id)
    try:
        _bucket(db).delete(doc["gridfs_id"])
    except gridfs.errors.NoFile:
        pass
    db.documents.delete_one({"_id": doc_id})
    db.receipts.update_many({"user_id": user_id, "document_id": doc_id}, {"$set": {"document_id": None}})


def delete_all_files(db: Database, user_id: str) -> int:
    """Remove every stored file blob for a user (account deletion)."""
    bucket = _bucket(db)
    count = 0
    for f in db["vault.files"].find({"metadata.user_id": user_id}, {"_id": 1}):
        bucket.delete(f["_id"])
        count += 1
    return count


def expiring(db: Database, user_id: str, within_days: int = 30) -> list[dict[str, Any]]:
    today = date.today()
    horizon = (today + timedelta(days=within_days)).isoformat()
    docs = db.documents.find({"user_id": user_id, "expires_on": {"$ne": None, "$gte": today.isoformat(), "$lte": horizon}})
    return [public(d) for d in docs]
