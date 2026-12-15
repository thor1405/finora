"""Whole-database backup and restore (administrators, via the CLI).

Writes MongoDB Extended JSON, one document per line, with a header line.
Encrypted fields stay encrypted, so a backup is useless without
FINORA_ENCRYPTION_KEYS. Keep the keys and the backup in different places.
"""

from __future__ import annotations

import json
from pathlib import Path

from bson import json_util
from pymongo.database import Database

from app.core.errors import AppError

SKIP = {"_locks"}


def dump_database(db: Database, path: Path) -> int:
    n = 0
    with path.open("w", encoding="utf-8") as f:
        f.write(json.dumps({"format": "finora-backup", "version": 1}) + "\n")
        for name in sorted(db.list_collection_names()):
            if name in SKIP or name.startswith("system."):
                continue
            for doc in db[name].find():
                f.write(json_util.dumps({"c": name, "d": doc}, json_options=json_util.CANONICAL_JSON_OPTIONS) + "\n")
                n += 1
    return n


def restore_database(db: Database, path: Path, force: bool = False) -> int:
    existing = [c for c in db.list_collection_names() if c not in SKIP and c != "_migrations" and not c.startswith("system.")]
    if existing and any(db[c].estimated_document_count() for c in existing) and not force:
        raise AppError("not_empty", "The database isn't empty. Restore into a new database or pass --force.", 409)
    n = 0
    with path.open(encoding="utf-8") as f:
        header = json.loads(f.readline())
        if header.get("format") != "finora-backup":
            raise AppError("invalid_backup", "That isn't a FINORA backup file.", 422)
        batch: dict[str, list] = {}
        for line in f:
            row = json_util.loads(line)
            batch.setdefault(row["c"], []).append(row["d"])
            if len(batch[row["c"]]) >= 500:
                n += _flush(db, row["c"], batch.pop(row["c"]))
        for name, docs in batch.items():
            n += _flush(db, name, docs)
    return n


def _flush(db: Database, name: str, docs: list) -> int:
    from pymongo import ReplaceOne

    db[name].bulk_write([ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in docs], ordered=False)
    return len(docs)
