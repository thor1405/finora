"""Authentication, session and account-security business logic (MongoDB)."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from fastapi import status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core import security
from app.core.config import get_settings
from app.core.crypto import keyed_hash
from app.core.errors import AppError
from app.core.request_context import ClientInfo
from app.db.mongo import as_utc, new_id, transaction, utcnow
from app.services import audit
from app.services.users import DEFAULT_PREFERENCES, dec, enc

_TOUCH_INTERVAL = timedelta(minutes=5)

# Every collection holding user-owned documents (keyed by ``user_id``).
# Account deletion and data export iterate this list, so a new feature must
# register its collection here (a test asserts nothing is left behind).
USER_COLLECTIONS = (
    "sessions", "recovery_codes", "wallets", "categories", "transactions", "transaction_revisions",
    "budgets", "goals", "goal_contributions", "subscriptions", "debts", "debt_payments", "recurring",
    "wishlist", "memories", "rules", "rule_runs", "notifications", "documents", "proposals", "agent_runs", "achievements", "copilot_history",
    "exchange_rates", "health_snapshots", "receipts",
)


def _invalid_credentials() -> AppError:
    return AppError("invalid_credentials", "Email or password is incorrect.", status.HTTP_401_UNAUTHORIZED)


@dataclass
class IssuedSession:
    session: dict[str, Any]
    token: str
    csrf_token: str


# --- Registration & login ---------------------------------------------------------

def register(db: Database, *, email: str, password: str, full_name: str | None, client: ClientInfo,
             is_demo: bool = False) -> dict[str, Any]:
    policy = security.check_password_policy(password, email=email)
    if not policy.ok:
        raise AppError("weak_password", " ".join(policy.problems), status.HTTP_422_UNPROCESSABLE_CONTENT)
    now = utcnow()
    user = {
        "_id": new_id(),
        "email": email,
        "password_hash": security.hash_password(password),
        "full_name": enc(full_name or None),
        "role": "user",
        "is_active": True,
        "is_demo": is_demo,
        "password_changed_at": now,
        "last_login_at": None,
        "totp_secret": None,
        "totp_enabled": False,
        "totp_last_used_step": None,
        "preferences": dict(DEFAULT_PREFERENCES),
        "created_at": now,
        "updated_at": now,
    }
    try:
        db.users.insert_one(user)
    except DuplicateKeyError as exc:
        raise AppError("email_taken", "An account with this email already exists.", status.HTTP_409_CONFLICT) from exc
    from app.services.ledger import seed_default_categories

    seed_default_categories(db, user["_id"])
    audit.record(db, "auth.register", user_id=user["_id"], client=client)
    return user


def authenticate(db: Database, *, email: str, password: str, totp_code: str | None, recovery_code: str | None,
                 client: ClientInfo) -> dict[str, Any]:
    user = db.users.find_one({"email": email})
    password_ok = security.verify_password(user["password_hash"] if user else None, password)
    if user is None or not password_ok or not user.get("is_active", True):
        if user is not None:
            audit.record(db, "auth.login_failed", user_id=user["_id"], client=client, details={"reason": "password"})
        raise _invalid_credentials()

    updates: dict[str, Any] = {}
    if user.get("totp_enabled"):
        if recovery_code:
            if not _consume_recovery_code(db, user, recovery_code):
                audit.record(db, "auth.login_failed", user_id=user["_id"], client=client, details={"reason": "recovery_code"})
                raise AppError("invalid_two_factor", "That recovery code is not valid.", status.HTTP_401_UNAUTHORIZED)
            audit.record(db, "auth.recovery_code_used", user_id=user["_id"], client=client)
        elif not totp_code:
            raise AppError("two_factor_required", "Enter the code from your authenticator app.", status.HTTP_401_UNAUTHORIZED)
        else:
            step = _verify_totp(user, totp_code)
            if step is None:
                audit.record(db, "auth.login_failed", user_id=user["_id"], client=client, details={"reason": "totp"})
                raise AppError("invalid_two_factor", "That code is not valid. Try again.", status.HTTP_401_UNAUTHORIZED)
            updates["totp_last_used_step"] = step

    if security.password_needs_rehash(user["password_hash"]):
        updates["password_hash"] = security.hash_password(password)
    updates["last_login_at"] = utcnow()
    db.users.update_one({"_id": user["_id"]}, {"$set": updates})
    user.update(updates)
    return user


def _verify_totp(user: dict[str, Any], code: str) -> int | None:
    secret = dec(user.get("totp_secret"))
    if not secret:
        return None
    return security.verify_totp(secret, code, last_used_step=user.get("totp_last_used_step"))


def _verify_and_mark_totp(db: Database, user: dict[str, Any], code: str) -> bool:
    step = _verify_totp(user, code)
    if step is None:
        return False
    # Atomic compare-and-set prevents a concurrent replay of the same code.
    res = db.users.update_one(
        {"_id": user["_id"], "$or": [{"totp_last_used_step": None}, {"totp_last_used_step": {"$lt": step}}]},
        {"$set": {"totp_last_used_step": step}},
    )
    user["totp_last_used_step"] = step
    return res.modified_count == 1


def _hash_recovery_code(code: str) -> str:
    return keyed_hash("recovery:" + security.normalise_recovery_code(code))


def _consume_recovery_code(db: Database, user: dict[str, Any], code: str) -> bool:
    res = db.recovery_codes.update_one(
        {"user_id": user["_id"], "code_hash": _hash_recovery_code(code), "used_at": None},
        {"$set": {"used_at": utcnow()}},
    )
    return res.modified_count == 1


def reauthenticate(db: Database, user: dict[str, Any], *, password: str, totp_code: str | None) -> None:
    if not security.verify_password(user["password_hash"], password):
        raise AppError("invalid_credentials", "Password is incorrect.", status.HTTP_401_UNAUTHORIZED)
    if user.get("totp_enabled"):
        if not totp_code:
            raise AppError("two_factor_required", "Enter your authenticator code.", status.HTTP_401_UNAUTHORIZED)
        if not _verify_and_mark_totp(db, user, totp_code):
            raise AppError("invalid_two_factor", "That code is not valid.", status.HTTP_401_UNAUTHORIZED)


# --- Sessions -----------------------------------------------------------------------

def issue_session(db: Database, user: dict[str, Any], client: ClientInfo) -> IssuedSession:
    settings = get_settings()
    token, csrf, now = security.generate_token(32), security.generate_token(32), utcnow()
    session = {
        "_id": new_id(),
        "user_id": user["_id"],
        "token_hash": keyed_hash(token),
        "csrf_token_hash": keyed_hash("csrf:" + csrf),
        "created_at": now,
        "last_seen_at": now,
        "expires_at": now + timedelta(hours=settings.session_ttl_hours),
        "revoked_at": None,
        "ip_address": client.ip,
        "user_agent": client.user_agent,
    }
    db.sessions.insert_one(session)
    return IssuedSession(session=session, token=token, csrf_token=csrf)


def resolve_session(db: Database, token: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if not token or len(token) > 128:
        return None
    session = db.sessions.find_one({"token_hash": keyed_hash(token)})
    if session is None or session.get("revoked_at") is not None:
        return None
    now = utcnow()
    idle = timedelta(hours=get_settings().session_idle_timeout_hours)
    if as_utc(session["expires_at"]) <= now or as_utc(session["last_seen_at"]) + idle <= now:
        return None
    user = db.users.find_one({"_id": session["user_id"]})
    if user is None or not user.get("is_active", True):
        return None
    if now - as_utc(session["last_seen_at"]) >= _TOUCH_INTERVAL:
        db.sessions.update_one({"_id": session["_id"]}, {"$set": {"last_seen_at": now}})
        session["last_seen_at"] = now
    return session, user


def verify_csrf(session: dict[str, Any], csrf_token: str | None) -> bool:
    if not csrf_token:
        return False
    return secrets.compare_digest(session["csrf_token_hash"], keyed_hash("csrf:" + csrf_token))


def list_sessions(db: Database, user: dict[str, Any]) -> list[dict[str, Any]]:
    return list(db.sessions.find(
        {"user_id": user["_id"], "revoked_at": None, "expires_at": {"$gt": utcnow()}}
    ).sort("last_seen_at", -1))


def revoke_session(db: Database, user: dict[str, Any], session_id: str, client: ClientInfo) -> None:
    res = db.sessions.update_one(
        {"_id": session_id, "user_id": user["_id"], "revoked_at": None}, {"$set": {"revoked_at": utcnow()}}
    )
    if res.modified_count == 0:
        raise AppError("not_found", "Session not found.", status.HTTP_404_NOT_FOUND)
    audit.record(db, "session.revoke", user_id=user["_id"], client=client, entity_type="session", entity_id=session_id)


def revoke_all_sessions(db: Database, user: dict[str, Any], *, except_id: str | None = None) -> int:
    q: dict[str, Any] = {"user_id": user["_id"], "revoked_at": None}
    if except_id:
        q["_id"] = {"$ne": except_id}
    return db.sessions.update_many(q, {"$set": {"revoked_at": utcnow()}}).modified_count


# --- Password ----------------------------------------------------------------------

def change_password(db: Database, user: dict[str, Any], *, current: str, new: str, current_session_id: str,
                    client: ClientInfo) -> int:
    if not security.verify_password(user["password_hash"], current):
        raise AppError("invalid_credentials", "Current password is incorrect.", status.HTTP_401_UNAUTHORIZED)
    policy = security.check_password_policy(new, email=user["email"])
    if not policy.ok:
        raise AppError("weak_password", " ".join(policy.problems), status.HTTP_422_UNPROCESSABLE_CONTENT)
    if security.verify_password(user["password_hash"], new):
        raise AppError("password_reused", "Choose a password different from your current one.", 422)
    db.users.update_one({"_id": user["_id"]}, {"$set": {
        "password_hash": security.hash_password(new), "password_changed_at": utcnow(), "updated_at": utcnow()}})
    revoked = revoke_all_sessions(db, user, except_id=current_session_id)
    audit.record(db, "auth.password_change", user_id=user["_id"], client=client, details={"sessions_revoked": revoked})
    return revoked


# --- Two-factor ------------------------------------------------------------------------

def begin_totp_setup(db: Database, user: dict[str, Any], client: ClientInfo) -> tuple[str, str]:
    if user.get("totp_enabled"):
        raise AppError("already_enabled", "Two-factor authentication is already enabled.", status.HTTP_409_CONFLICT)
    secret = security.new_totp_secret()
    db.users.update_one({"_id": user["_id"]}, {"$set": {"totp_secret": enc(secret), "totp_last_used_step": None}})
    audit.record(db, "2fa.setup_started", user_id=user["_id"], client=client)
    return secret, security.totp_provisioning_uri(secret, user["email"])


def confirm_totp_setup(db: Database, user: dict[str, Any], code: str, client: ClientInfo) -> list[str]:
    if user.get("totp_enabled"):
        raise AppError("already_enabled", "Two-factor authentication is already enabled.", status.HTTP_409_CONFLICT)
    if not user.get("totp_secret"):
        raise AppError("setup_not_started", "Start two-factor setup first.", status.HTTP_400_BAD_REQUEST)
    if not _verify_and_mark_totp(db, user, code):
        raise AppError("invalid_two_factor", "That code is not valid. Check your device clock and try again.", 400)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"totp_enabled": True}})
    codes = _replace_recovery_codes(db, user)
    audit.record(db, "2fa.enabled", user_id=user["_id"], client=client)
    return codes


def regenerate_recovery_codes(db: Database, user: dict[str, Any], client: ClientInfo) -> list[str]:
    if not user.get("totp_enabled"):
        raise AppError("not_enabled", "Two-factor authentication is not enabled.", status.HTTP_400_BAD_REQUEST)
    codes = _replace_recovery_codes(db, user)
    audit.record(db, "2fa.recovery_codes_regenerated", user_id=user["_id"], client=client)
    return codes


def _replace_recovery_codes(db: Database, user: dict[str, Any]) -> list[str]:
    codes = security.generate_recovery_codes()
    with transaction(db) as s:
        db.recovery_codes.delete_many({"user_id": user["_id"]}, session=s)
        db.recovery_codes.insert_many(
            [{"_id": new_id(), "user_id": user["_id"], "code_hash": _hash_recovery_code(c), "used_at": None} for c in codes],
            session=s,
        )
    return codes


def disable_totp(db: Database, user: dict[str, Any], *, password: str, totp_code: str | None, client: ClientInfo) -> None:
    if not user.get("totp_enabled"):
        raise AppError("not_enabled", "Two-factor authentication is not enabled.", status.HTTP_400_BAD_REQUEST)
    reauthenticate(db, user, password=password, totp_code=totp_code)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"totp_enabled": False, "totp_secret": None, "totp_last_used_step": None}})
    db.recovery_codes.delete_many({"user_id": user["_id"]})
    audit.record(db, "2fa.disabled", user_id=user["_id"], client=client)


# --- Account lifecycle ---------------------------------------------------------------------

def delete_account(db: Database, user: dict[str, Any], *, password: str, totp_code: str | None, client: ClientInfo) -> None:
    reauthenticate(db, user, password=password, totp_code=totp_code)
    uid = user["_id"]
    from app.services import vault

    vault.delete_all_files(db, uid)
    with transaction(db) as s:
        for name in USER_COLLECTIONS:
            db[name].delete_many({"user_id": uid}, session=s)
        # Shared groups: keep the member row (others' balances depend on it) but unlink the account.
        db.groups.update_many(
            {"members.user_id": uid},
            {"$set": {"members.$[m].user_id": None, "members.$[m].name": "Former member"}},
            array_filters=[{"m.user_id": uid}],
            session=s,
        )
        db.audit_logs.update_many({"user_id": uid}, {"$set": {"user_id": None}}, session=s)
        db.users.delete_one({"_id": uid}, session=s)
        audit.record(db, "account.deleted", user_id=None, client=client,
                     details={"subject": hashlib.sha256(uid.encode()).hexdigest()[:16]}, session=s)


def export_account(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    from app.services.export_registry import collect_sections
    from app.services.users import preferences

    return {
        "format": "finora-export",
        "format_version": 2,
        "exported_at": utcnow().isoformat(),
        "profile": {
            "id": user["_id"],
            "email": user["email"],
            "full_name": dec(user.get("full_name")),
            "created_at": user["created_at"].isoformat(),
            "two_factor_enabled": user.get("totp_enabled", False),
        },
        "preferences": preferences(user),
        "sessions": [
            {"created_at": s["created_at"].isoformat(), "last_seen_at": s["last_seen_at"].isoformat(),
             "ip_address": s.get("ip_address"), "user_agent": s.get("user_agent"), "revoked": s.get("revoked_at") is not None}
            for s in db.sessions.find({"user_id": user["_id"]})
        ],
        "audit_log": [
            {"action": a["action"], "created_at": a["created_at"].isoformat(), "ip_address": a.get("ip_address")}
            for a in db.audit_logs.find({"user_id": user["_id"]}).sort("created_at", 1)
        ],
        **collect_sections(db, user),
    }
