"""Operational commands.

    python -m app.cli generate-secrets [--force]   write a development .env with fresh keys
    python -m app.cli migrate                      apply pending MongoDB index/data migrations
    python -m app.cli rotate-keys                  re-encrypt encrypted fields with the primary key
    python -m app.cli purge                        apply audit-log / session retention policies
    python -m app.cli seed-demo [--email E]        create a clearly-labelled demo account with fictional data
    python -m app.cli backup PATH                  dump the database to a JSON-lines file
    python -m app.cli restore PATH [--force]       restore a dump into an empty database
"""

from __future__ import annotations

import argparse
import secrets
import sys
from datetime import timedelta
from pathlib import Path


def generate_secrets(force: bool) -> int:
    from cryptography.fernet import Fernet

    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists() and not force:
        print(f"{env_path} already exists. Use --force to overwrite (this makes existing encrypted data unreadable).")
        return 1
    example = Path(__file__).resolve().parent.parent / ".env.example"
    lines = example.read_text(encoding="utf-8").splitlines() if example.exists() else []
    values = {
        "FINORA_ENCRYPTION_KEYS": Fernet.generate_key().decode(),
        "FINORA_SESSION_SECRET": secrets.token_urlsafe(48),
    }
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        out.append(f"{key}={values.pop(key)}" if key in values else line)
    out.extend(f"{k}={v}" for k, v in values.items())
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Wrote {env_path}. Keep it secret and back up FINORA_ENCRYPTION_KEYS separately.")
    return 0


def _db():
    from app.db.mongo import get_database

    return get_database()


def migrate() -> int:
    from app.db.migrations import run_migrations

    ran = run_migrations(_db())
    print(f"Applied migrations: {ran or 'none (up to date)'}")
    return 0


def rotate_keys() -> int:
    """Re-encrypt every encrypted field with the primary (first) key."""
    from app.core.crypto import rotate

    db = _db()
    count = 0
    for coll, fields in (("users", ("full_name", "totp_secret")), ("transactions", ("notes",)), ("memories", ("text",)),
                         ("documents", ("wrapped_key",))):
        for doc in db[coll].find({"$or": [{f: {"$type": "string"}} for f in fields]}, {f: 1 for f in fields}):
            update = {f: rotate(doc[f]) for f in fields if isinstance(doc.get(f), str)}
            if update:
                db[coll].update_one({"_id": doc["_id"]}, {"$set": update})
                count += 1
    print(f"Re-encrypted {count} documents.")
    return 0


def purge() -> int:
    from app.core.config import get_settings
    from app.db.mongo import utcnow
    from app.services import audit

    s = get_settings()
    db = _db()
    logs = audit.purge_expired(db, s.audit_log_retention_days)
    cutoff = utcnow() - timedelta(days=s.revoked_session_retention_days)
    sessions = db.sessions.delete_many({"$or": [{"revoked_at": {"$lt": cutoff}}, {"expires_at": {"$lt": cutoff}}]}).deleted_count
    print(f"Purged {logs} audit entries and {sessions} stale sessions.")
    return 0


def seed_demo(email: str) -> int:
    from app.services import demo

    result = demo.seed_demo_account(_db(), email)
    print(f"Demo account ready: {result['email']} (fictional data, labelled as demo). Password: {result['password']}")
    return 0


def backup(path: str) -> int:
    from app.services import backup as backup_service

    n = backup_service.dump_database(_db(), Path(path))
    print(f"Wrote {n} documents to {path} (encrypted fields stay encrypted; keep your keys to restore).")
    return 0


def restore(path: str, force: bool) -> int:
    from app.services import backup as backup_service

    n = backup_service.restore_database(_db(), Path(path), force=force)
    print(f"Restored {n} documents from {path}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finora")
    sub = parser.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate-secrets")
    g.add_argument("--force", action="store_true")
    sub.add_parser("migrate")
    sub.add_parser("rotate-keys")
    sub.add_parser("purge")
    d = sub.add_parser("seed-demo")
    d.add_argument("--email", default="demo@example.com")
    b = sub.add_parser("backup")
    b.add_argument("path")
    r = sub.add_parser("restore")
    r.add_argument("path")
    r.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "generate-secrets":
        return generate_secrets(args.force)
    handlers = {
        "migrate": migrate,
        "rotate-keys": rotate_keys,
        "purge": purge,
        "seed-demo": lambda: seed_demo(args.email),
        "backup": lambda: backup(args.path),
        "restore": lambda: restore(args.path, args.force),
    }
    return handlers[args.cmd]()


if __name__ == "__main__":
    sys.exit(main())
