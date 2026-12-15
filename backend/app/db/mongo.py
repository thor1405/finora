"""MongoDB access layer.

* One ``MongoClient`` per process (thread-safe, pooled).
* Ids are UUID strings, timestamps are timezone-aware UTC ``datetime``s,
  calendar dates are ISO ``YYYY-MM-DD`` strings (sortable, timezone-free) and
  money is integer minor units.
* :func:`transaction` gives multi-document ACID transactions on replica sets
  (MongoDB Atlas, or a local ``--replSet``); on a standalone dev server it
  degrades to best-effort single-document atomicity and logs that once.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from pymongo import MongoClient
from pymongo.client_session import ClientSession
from pymongo.database import Database

from app.core.config import get_settings

log = logging.getLogger("finora.db")


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def new_id() -> str:
    return str(uuid.uuid4())


@lru_cache
def get_client() -> MongoClient:
    s = get_settings()
    return MongoClient(
        s.mongodb_uri,
        tz_aware=True,
        tzinfo=UTC,
        uuidRepresentation="standard",
        serverSelectionTimeoutMS=s.mongodb_timeout_ms,
        appname="finora-api",
        retryWrites=True,
    )


def get_database() -> Database:
    return get_client()[get_settings().mongodb_db]


def get_db() -> Iterator[Database]:
    """FastAPI dependency."""
    yield get_database()


_txn_support: dict[int, bool] = {}


def supports_transactions(db: Database) -> bool:
    key = id(db.client)
    if key not in _txn_support:
        hello = db.client.admin.command("hello")
        _txn_support[key] = bool(hello.get("setName")) or hello.get("msg") == "isdbgrid"
        if not _txn_support[key]:
            log.warning("MongoDB is standalone: multi-document transactions unavailable (use a replica set / Atlas).")
    return _txn_support[key]


@contextmanager
def transaction(db: Database) -> Iterator[ClientSession | None]:
    """``with transaction(db) as s: db.x.insert_one(doc, session=s)``."""
    if not supports_transactions(db):
        yield None
        return
    with db.client.start_session() as session, session.start_transaction():
        yield session


def strip_id(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Rename ``_id`` → ``id`` for API output."""
    if doc is None:
        return None
    out = dict(doc)
    out["id"] = out.pop("_id")
    return out
