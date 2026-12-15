"""Recurring transactions (rent, salary, SIPs…) and the financial calendar."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.db.mongo import new_id, utcnow
from app.services import txview

CADENCES = ("daily", "weekly", "monthly", "quarterly", "yearly")
log = logging.getLogger("finora.recurring")


def advance(d: date, cadence: str, interval: int = 1, anchor_day: int | None = None) -> date:
    if cadence == "daily":
        return d + timedelta(days=interval)
    if cadence == "weekly":
        return d + timedelta(weeks=interval)
    months = {"monthly": 1, "quarterly": 3, "yearly": 12}[cadence] * interval
    nxt = txview.add_months(d, months)
    if anchor_day:  # keep e.g. the 31st where the month allows it
        import calendar

        nxt = nxt.replace(day=min(anchor_day, calendar.monthrange(nxt.year, nxt.month)[1]))
    return nxt


def get(db: Database, uid: str, rid: str) -> dict[str, Any]:
    r = db.recurring.find_one({"_id": rid, "user_id": uid})
    if not r:
        raise AppError("not_found", "Recurring item not found.", 404)
    return r


def create(db: Database, user: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    from app.services import ledger

    if data.get("cadence") not in CADENCES:
        raise AppError("invalid_cadence", "Unknown cadence.", 422)
    ledger.get_wallet(db, user["_id"], data["wallet_id"])
    # validate the template like a real transaction
    ledger._build(db, user, {**data, "date": data["next_date"]})  # noqa: SLF001
    doc = {"_id": new_id(), "user_id": user["_id"], "interval": 1, "auto_create": False, "active": True,
           "anchor_day": date.fromisoformat(data["next_date"]).day, "created_at": utcnow(), "last_created": None, **data}
    db.recurring.insert_one(doc)
    return doc


def update(db: Database, uid: str, rid: str, patch: dict[str, Any]) -> dict[str, Any]:
    get(db, uid, rid)
    if "next_date" in patch:
        patch["anchor_day"] = date.fromisoformat(patch["next_date"]).day
    db.recurring.update_one({"_id": rid}, {"$set": patch})
    return get(db, uid, rid)


def delete(db: Database, uid: str, rid: str) -> None:
    get(db, uid, rid)
    db.recurring.delete_one({"_id": rid})


def occurrences(r: dict[str, Any], start: date, end: date) -> list[date]:
    out, d = [], date.fromisoformat(r["next_date"])
    stop = date.fromisoformat(r["end_date"]) if r.get("end_date") else None
    while d <= end and len(out) < 400:
        if stop and d > stop:
            break
        if d >= start:
            out.append(d)
        d = advance(d, r["cadence"], r.get("interval", 1), r.get("anchor_day"))
    return out


def run_due(db: Database, user: dict[str, Any], today: date | None = None) -> list[str]:
    """Create transactions for auto-create rules that are due. Idempotent per (rule, date)."""
    from app.services import ledger, notifications

    today = today or date.today()
    created = []
    for r in db.recurring.find({"user_id": user["_id"], "active": True, "next_date": {"$lte": today.isoformat()}}):
        d = date.fromisoformat(r["next_date"])
        while d <= today:
            if r.get("end_date") and d.isoformat() > r["end_date"]:
                db.recurring.update_one({"_id": r["_id"]}, {"$set": {"active": False}})
                break
            if r.get("auto_create"):
                try:
                    t = ledger.create_transaction(db, user, {
                        "kind": r["kind"], "amount_minor": r["amount_minor"], "wallet_id": r["wallet_id"],
                        "to_wallet_id": r.get("to_wallet_id"), "category_id": r.get("category_id"), "date": d.isoformat(),
                        "description": r.get("description") or r["name"], "merchant": r.get("merchant"),
                        "payment_method": r.get("payment_method"), "allow_duplicate": True,
                        "idempotency_key": f"recurring:{r['_id']}:{d.isoformat()}",
                    }, source="recurring")
                    created.append(t["_id"])
                except AppError as exc:
                    notifications.notify(db, user["_id"], "recurring_failed", f"Couldn't add “{r['name']}”",
                                         exc.message, dedupe_key=f"recurring-failed:{r['_id']}:{d.isoformat()}", severity="warning")
            else:
                notifications.notify(db, user["_id"], "recurring_due", f"{r['name']} is due",
                                     "Confirm it in Recurring when it's paid.", dedupe_key=f"recurring-due:{r['_id']}:{d.isoformat()}",
                                     link="/recurring")
            d = advance(d, r["cadence"], r.get("interval", 1), r.get("anchor_day"))
        db.recurring.update_one({"_id": r["_id"]}, {"$set": {"next_date": d.isoformat(), "last_created": today.isoformat()}})
    return created


def upcoming(db: Database, uid: str, days: int = 30) -> list[dict[str, Any]]:
    start, end = date.today(), date.today() + timedelta(days=days)
    out = []
    for r in db.recurring.find({"user_id": uid, "active": True}):
        for d in occurrences(r, start, end):
            out.append({"date": d.isoformat(), "type": "recurring", "id": r["_id"], "title": r["name"], "kind": r["kind"],
                        "amount_minor": r["amount_minor"], "auto_create": r.get("auto_create", False)})
    return sorted(out, key=lambda x: x["date"])


def calendar_month(db: Database, user: dict[str, Any], month: str) -> dict[str, Any]:
    """Everything with a date in a month: daily totals, bills, renewals, EMIs, goal deadlines, expiring documents."""
    from app.services.subscriptions import CADENCES as SUB_CADENCES
    from app.services.subscriptions import next_date as sub_next

    uid = user["_id"]
    try:
        first = date.fromisoformat(month + "-01")
    except ValueError as exc:
        raise AppError("invalid_month", "Month must be YYYY-MM.", 422) from exc
    last = txview.month_bounds(first)[1]
    flows = txview.load(db, uid, first.isoformat(), last.isoformat())
    days: dict[str, dict[str, int]] = defaultdict(lambda: {"income_minor": 0, "expense_minor": 0, "count": 0})
    for r in flows.rows:
        days[r["date"]]["income_minor"] += r["earn"]
        days[r["date"]]["expense_minor"] += r["spend"]
        days[r["date"]]["count"] += 1
    events: list[dict[str, Any]] = []
    for r in db.recurring.find({"user_id": uid, "active": True}):
        for d in occurrences(r, first, last):
            events.append({"date": d.isoformat(), "type": "recurring", "title": r["name"], "amount_minor": r["amount_minor"], "kind": r["kind"]})
    for s in db.subscriptions.find({"user_id": uid, "status": "active"}):
        anchor = s.get("next_due")
        if not anchor or s.get("cadence") not in SUB_CADENCES:
            continue
        d = date.fromisoformat(anchor)
        guard = 0
        while d < first and guard < 600:
            d = sub_next(d, s["cadence"])
            guard += 1
        while d <= last and guard < 700:
            events.append({"date": d.isoformat(), "type": "subscription", "title": s["name"], "amount_minor": s["amount_minor"], "kind": "expense"})
            d = sub_next(d, s["cadence"])
            guard += 1
    import calendar as _cal

    for debt in db.debts.find({"user_id": uid, "closed": {"$ne": True}, "due_day": {"$ne": None}}):
        dd = min(int(debt["due_day"]), _cal.monthrange(first.year, first.month)[1])
        events.append({"date": first.replace(day=dd).isoformat(), "type": "debt", "title": f"{debt['name']} payment",
                       "amount_minor": debt.get("min_payment_minor"), "kind": "expense"})
    for g in db.goals.find({"user_id": uid, "target_date": {"$gte": first.isoformat(), "$lte": last.isoformat()}}):
        events.append({"date": g["target_date"], "type": "goal", "title": f"Goal deadline: {g['name']}"})
    for d in db.documents.find({"user_id": uid, "expires_on": {"$gte": first.isoformat(), "$lte": last.isoformat()}}):
        events.append({"date": d["expires_on"], "type": "document", "title": f"Expires: {d['filename']}"})
    return {"month": month, "days": dict(days), "events": sorted(events, key=lambda e: e["date"]), "unconverted_count": flows.unconverted}
