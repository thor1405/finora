"""Savings goals with contributions, withdrawals and progress projections."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.db.mongo import new_id, transaction, utcnow
from app.services import txview
from app.services.users import base_currency

GOAL_KINDS = ("emergency_fund", "vacation", "vehicle", "home", "education", "wedding", "gadget", "retirement", "debt_free", "other")


def get(db: Database, uid: str, gid: str) -> dict[str, Any]:
    g = db.goals.find_one({"_id": gid, "user_id": uid})
    if not g:
        raise AppError("not_found", "Goal not found.", 404)
    return g


def create(db: Database, user: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    if data.get("kind", "other") not in GOAL_KINDS:
        raise AppError("invalid_kind", "Unknown goal type.", 422)
    doc = {"_id": new_id(), "user_id": user["_id"], "kind": "other", "priority": 3, "currency": base_currency(user),
           "saved_minor": 0, "archived": False, "completed_at": None, "created_at": utcnow(), **data}
    db.goals.insert_one(doc)
    return doc


def update(db: Database, uid: str, gid: str, patch: dict[str, Any]) -> dict[str, Any]:
    get(db, uid, gid)
    db.goals.update_one({"_id": gid}, {"$set": patch})
    return get(db, uid, gid)


def delete(db: Database, uid: str, gid: str) -> None:
    get(db, uid, gid)
    with transaction(db) as s:
        db.goal_contributions.delete_many({"user_id": uid, "goal_id": gid}, session=s)
        db.goals.delete_one({"_id": gid}, session=s)


def contribute(db: Database, user: dict[str, Any], gid: str, amount_minor: int, day: str, note: str | None = None) -> dict[str, Any]:
    """Positive amounts add to a goal, negative amounts withdraw. Withdrawals can't exceed what's saved."""
    uid = user["_id"]
    if amount_minor == 0:
        raise AppError("invalid_amount", "Amount can't be zero.", 422)
    with transaction(db) as s:
        g = db.goals.find_one({"_id": gid, "user_id": uid}, session=s)
        if not g:
            raise AppError("not_found", "Goal not found.", 404)
        if g["saved_minor"] + amount_minor < 0:
            raise AppError("insufficient_goal_balance", "You can't withdraw more than this goal holds.", 422)
        res = db.goals.update_one({"_id": gid, "saved_minor": g["saved_minor"]},
                                  {"$inc": {"saved_minor": amount_minor}}, session=s)
        if res.modified_count != 1:
            raise AppError("conflict", "The goal changed at the same time. Try again.", 409)
        db.goal_contributions.insert_one({"_id": new_id(), "user_id": uid, "goal_id": gid, "amount_minor": amount_minor,
                                          "date": day, "note": note, "created_at": utcnow()}, session=s)
        new_saved = g["saved_minor"] + amount_minor
        if new_saved >= g["target_minor"] and not g.get("completed_at"):
            db.goals.update_one({"_id": gid}, {"$set": {"completed_at": utcnow()}}, session=s)
    return progress(db, user, get(db, uid, gid))


def contributions(db: Database, uid: str, gid: str) -> list[dict[str, Any]]:
    get(db, uid, gid)
    return [{"id": c["_id"], "amount_minor": c["amount_minor"], "date": c["date"], "note": c.get("note")}
            for c in db.goal_contributions.find({"user_id": uid, "goal_id": gid}).sort("date", -1)]


def progress(db: Database, user: dict[str, Any], g: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    remaining = max(g["target_minor"] - g["saved_minor"], 0)
    since = (today - timedelta(days=90)).isoformat()
    recent = sum(c["amount_minor"] for c in db.goal_contributions.find({"user_id": g["user_id"], "goal_id": g["_id"], "date": {"$gte": since}}))
    monthly_pace = round(recent / 3)
    required = None
    months_left = None
    if g.get("target_date"):
        td = date.fromisoformat(g["target_date"])
        months_left = max((td.year - today.year) * 12 + td.month - today.month, 0)
        required = remaining if months_left == 0 else -(-remaining // months_left)
    projected = None
    if remaining == 0:
        projected = today.isoformat()
    elif monthly_pace > 0:
        projected = txview.add_months(today, -(-remaining // monthly_pace)).isoformat()
    status = "completed" if remaining == 0 else "no_deadline" if required is None else (
        "on_track" if monthly_pace >= required else "behind" if monthly_pace > 0 else "not_started")
    return {
        "id": g["_id"], "name": g["name"], "kind": g.get("kind"), "target_minor": g["target_minor"], "saved_minor": g["saved_minor"],
        "remaining_minor": remaining, "pct": round(g["saved_minor"] / g["target_minor"] * 100, 1) if g["target_minor"] else 0,
        "target_date": g.get("target_date"), "months_left": months_left, "required_monthly_minor": required,
        "recent_monthly_pace_minor": monthly_pace, "projected_completion": projected, "status": status,
        "priority": g.get("priority", 3), "currency": g.get("currency"), "completed_at": g.get("completed_at"),
        "wallet_id": g.get("wallet_id"), "icon": g.get("icon"), "archived": g.get("archived", False),
    }


def list_goals(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    from app.services.ledger import balances_in_base

    goals = [progress(db, user, g) for g in db.goals.find({"user_id": user["_id"], "archived": {"$ne": True}}).sort("priority", 1)]
    allocated = sum(g["saved_minor"] for g in goals)
    assets = balances_in_base(db, user)["assets_minor"]
    return {"goals": goals, "allocated_minor": allocated, "assets_minor": assets,
            "over_allocated": allocated > assets,
            "note": "Goal balances are earmarks within your wallets; FINORA does not move money."}


def suggest_allocation(db: Database, user: dict[str, Any], monthly_amount_minor: int) -> list[dict[str, Any]]:
    """Split a monthly saving amount across goals: deadlines first (by need), then by priority."""
    goals = [g for g in list_goals(db, user)["goals"] if g["status"] != "completed"]
    left = monthly_amount_minor
    plan: dict[str, int] = defaultdict(int)
    for g in sorted(goals, key=lambda g: (g["required_monthly_minor"] is None, g["priority"], g["target_date"] or "9999")):
        need = g["required_monthly_minor"] if g["required_monthly_minor"] is not None else g["remaining_minor"]
        give = min(left, need, g["remaining_minor"])
        plan[g["id"]] += give
        left -= give
        if left <= 0:
            break
    return [{"goal_id": g["id"], "name": g["name"], "amount_minor": plan.get(g["id"], 0)} for g in goals] + (
        [{"goal_id": None, "name": "Unallocated", "amount_minor": left}] if left > 0 else [])
