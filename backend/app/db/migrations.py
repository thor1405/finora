"""Versioned schema migrations for MongoDB (indexes, backfills).

MongoDB is schemaless, but indexes, uniqueness and data backfills still need
versioning. Each migration runs once; applied versions are recorded in
``_migrations``. Run with ``python -m app.cli migrate`` (the API also runs
pending migrations at start-up).
"""

from __future__ import annotations

from collections.abc import Callable

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.database import Database

from app.db.mongo import utcnow

Migration = Callable[[Database], None]


def _m001_identity(db: Database) -> None:
    db.users.create_indexes([IndexModel([("email", ASCENDING)], unique=True)])
    db.sessions.create_indexes([
        IndexModel([("token_hash", ASCENDING)], unique=True),
        IndexModel([("user_id", ASCENDING), ("revoked_at", ASCENDING)]),
    ])
    db.recovery_codes.create_indexes([IndexModel([("user_id", ASCENDING)])])
    db.audit_logs.create_indexes([
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)]),
        IndexModel([("action", ASCENDING)]),
    ])


def _m002_ledger(db: Database) -> None:
    db.wallets.create_indexes([IndexModel([("user_id", ASCENDING), ("archived", ASCENDING)])])
    db.categories.create_indexes([IndexModel([("user_id", ASCENDING), ("kind", ASCENDING)])])
    db.transactions.create_indexes([
        IndexModel([("user_id", ASCENDING), ("date", DESCENDING), ("created_at", DESCENDING)]),
        IndexModel([("user_id", ASCENDING), ("postings.wallet_id", ASCENDING)]),
        IndexModel([("user_id", ASCENDING), ("category_id", ASCENDING), ("date", ASCENDING)]),
        IndexModel([("user_id", ASCENDING), ("fingerprint", ASCENDING)]),
        IndexModel([("user_id", ASCENDING), ("merchant_key", ASCENDING)]),
        IndexModel(
            [("user_id", ASCENDING), ("idempotency_key", ASCENDING)],
            unique=True,
            partialFilterExpression={"idempotency_key": {"$type": "string"}},
        ),
    ])
    db.transaction_revisions.create_indexes([IndexModel([("user_id", ASCENDING), ("transaction_id", ASCENDING)])])
    db.exchange_rates.create_indexes([
        IndexModel([("base", ASCENDING), ("quote", ASCENDING), ("date", DESCENDING), ("user_id", ASCENDING)]),
    ])


def _m003_planning(db: Database) -> None:
    for name in ("budgets", "goals", "subscriptions", "debts", "recurring", "wishlist", "memories", "rules",
                 "notifications", "documents", "proposals", "agent_runs", "rule_runs", "goal_contributions",
                 "debt_payments"):
        db[name].create_indexes([IndexModel([("user_id", ASCENDING)])])
    db.notifications.create_indexes([IndexModel([("user_id", ASCENDING), ("read_at", ASCENDING), ("created_at", DESCENDING)])])
    db.notifications.create_indexes([
        IndexModel([("user_id", ASCENDING), ("dedupe_key", ASCENDING)], unique=True,
                   partialFilterExpression={"dedupe_key": {"$type": "string"}})
    ])
    db.documents.create_indexes([IndexModel([("user_id", ASCENDING), ("sha256", ASCENDING)])])
    db.groups.create_indexes([IndexModel([("members.user_id", ASCENDING)])])
    db.group_expenses.create_indexes([IndexModel([("group_id", ASCENDING), ("date", DESCENDING)])])
    db.settlements.create_indexes([IndexModel([("group_id", ASCENDING)])])


MIGRATIONS: list[tuple[int, str, Migration]] = [
    (1, "identity, sessions, audit", _m001_identity),
    (2, "ledger: wallets, categories, transactions, fx", _m002_ledger),
    (3, "planning, intelligence, automation, records", _m003_planning),
]


def run_migrations(db: Database) -> list[int]:
    applied = {m["_id"] for m in db["_migrations"].find({}, {"_id": 1})}
    ran: list[int] = []
    for version, name, fn in MIGRATIONS:
        if version in applied:
            continue
        fn(db)
        db["_migrations"].insert_one({"_id": version, "name": name, "applied_at": utcnow()})
        ran.append(version)
    return ran
