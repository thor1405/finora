"""Subscription & recurring-charge detection and tracking.

Detection looks for merchants charged at a regular cadence with a stable
amount. FINORA cannot cancel anything: "cancelled" is only ever a status *you*
set, and if a charge from that merchant appears afterwards we flag it.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.db.mongo import new_id, utcnow
from app.services import txview
from app.services.users import base_currency

CADENCES = {"weekly": (5, 9, 7), "monthly": (26, 35, 30), "quarterly": (85, 97, 91), "yearly": (350, 380, 365)}
STATUSES = ("active", "paused", "marked_cancelled")


def _cadence(gaps: list[int]) -> str | None:
    if not gaps:
        return None
    med = statistics.median(gaps)
    for name, (lo, hi, _) in CADENCES.items():
        if lo <= med <= hi and all(lo - 4 <= g <= hi + 6 for g in gaps):
            return name
    return None


def next_date(last: date, cadence: str) -> date:
    if cadence == "monthly":
        return txview.add_months(last, 1)
    if cadence == "quarterly":
        return txview.add_months(last, 3)
    if cadence == "yearly":
        return txview.add_months(last, 12)
    return last + timedelta(days=CADENCES.get(cadence, (0, 0, 30))[2])


def detect(db: Database, user: dict[str, Any], lookback_days: int = 400) -> list[dict[str, Any]]:
    uid = user["_id"]
    start = (date.today() - timedelta(days=lookback_days)).isoformat()
    flows = txview.load(db, uid, start, date.today().isoformat(), kinds=("expense",))
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in flows.rows:
        if r["merchant_key"]:
            groups[r["merchant_key"]].append(r)
    tracked = {s["merchant_key"] for s in db.subscriptions.find({"user_id": uid}, {"merchant_key": 1})}
    out = []
    for key, rows in groups.items():
        if len(rows) < 2:
            continue
        # one charge per period: collapse same-day duplicates
        by_day: dict[str, int] = {}
        for r in rows:
            by_day[r["date"]] = by_day.get(r["date"], 0) + r["base"]
        days = sorted(by_day)
        dates = [date.fromisoformat(d) for d in days]
        gaps = [(b - a).days for a, b in zip(dates, dates[1:], strict=False)]
        cadence = _cadence(gaps)
        if not cadence or (cadence != "yearly" and len(days) < 3):
            continue
        amounts = [by_day[d] for d in days]
        mean = statistics.fmean(amounts)
        cv = statistics.pstdev(amounts) / mean if mean else 1
        if cv > 0.25:
            continue
        last = dates[-1]
        nxt = next_date(last, cadence)
        stale = (date.today() - last).days > CADENCES[cadence][1] * 1.6
        price_change = amounts[-1] - amounts[-2] if len(amounts) >= 2 else 0
        confidence = round(min(0.98, 0.5 + 0.1 * len(days) - cv), 2)
        out.append({
            "merchant_key": key, "name": rows[-1]["merchant"] or rows[-1]["description"], "cadence": cadence,
            "amount_minor": amounts[-1], "average_minor": round(mean), "occurrences": len(days), "last_charged": days[-1],
            "next_expected": nxt.isoformat(), "category_id": rows[-1]["category_id"], "wallet_id": rows[-1]["wallet_id"],
            "price_change_minor": price_change, "possibly_ended": stale, "confidence": max(confidence, 0.3),
            "tracked": key in tracked,
            "annual_cost_minor": round(amounts[-1] * {"weekly": 52, "monthly": 12, "quarterly": 4, "yearly": 1}[cadence]),
        })
    return sorted(out, key=lambda x: -x["annual_cost_minor"])


def detect_recurring_keys(db: Database, uid: str) -> set[str]:
    keys = {s["merchant_key"] for s in db.subscriptions.find({"user_id": uid, "status": "active"}, {"merchant_key": 1}) if s.get("merchant_key")}
    user = db.users.find_one({"_id": uid})
    if user:
        keys |= {d["merchant_key"] for d in detect(db, user) if not d["possibly_ended"]}
    return keys


def get(db: Database, uid: str, sid: str) -> dict[str, Any]:
    s = db.subscriptions.find_one({"_id": sid, "user_id": uid})
    if not s:
        raise AppError("not_found", "Subscription not found.", 404)
    return s


def create(db: Database, user: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    if data.get("cadence") not in CADENCES:
        raise AppError("invalid_cadence", "Cadence must be weekly, monthly, quarterly or yearly.", 422)
    from app.services.ledger import normalize_merchant

    doc = {"_id": new_id(), "user_id": user["_id"], "status": "active", "currency": base_currency(user),
           "merchant_key": normalize_merchant(data.get("merchant") or data["name"]), "price_history": [],
           "usage": None, "created_at": utcnow(), **data}
    doc["price_history"] = [{"date": date.today().isoformat(), "amount_minor": doc["amount_minor"]}]
    db.subscriptions.insert_one(doc)
    return doc


def update(db: Database, uid: str, sid: str, patch: dict[str, Any]) -> dict[str, Any]:
    cur = get(db, uid, sid)
    if "status" in patch and patch["status"] not in STATUSES:
        raise AppError("invalid_status", "Unknown status.", 422)
    ops: dict[str, Any] = {"$set": patch}
    if "amount_minor" in patch and patch["amount_minor"] != cur["amount_minor"]:
        ops["$push"] = {"price_history": {"date": date.today().isoformat(), "amount_minor": patch["amount_minor"]}}
    if patch.get("status") == "marked_cancelled":
        patch["marked_cancelled_on"] = date.today().isoformat()
    db.subscriptions.update_one({"_id": sid}, ops)
    return get(db, uid, sid)


def delete(db: Database, uid: str, sid: str) -> None:
    get(db, uid, sid)
    db.subscriptions.delete_one({"_id": sid})


def overview(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    uid = user["_id"]
    subs = list(db.subscriptions.find({"user_id": uid}).sort("next_due", 1))
    yearly = {"weekly": 52, "monthly": 12, "quarterly": 4, "yearly": 1}
    out = []
    for s in subs:
        charged_after = None
        if s["status"] == "marked_cancelled" and s.get("marked_cancelled_on") and s.get("merchant_key"):
            t = db.transactions.find_one({"user_id": uid, "kind": "expense", "merchant_key": s["merchant_key"],
                                          "date": {"$gt": s["marked_cancelled_on"]}}, sort=[("date", -1)])
            charged_after = t["date"] if t else None
        last = db.transactions.find_one({"user_id": uid, "kind": "expense", "merchant_key": s.get("merchant_key")}, sort=[("date", -1)])
        nd = s.get("next_due")
        if last and s["status"] == "active":
            nd = max(nd or "", next_date(date.fromisoformat(last["date"]), s["cadence"]).isoformat())
        out.append({
            "id": s["_id"], "name": s["name"], "amount_minor": s["amount_minor"], "cadence": s["cadence"], "status": s["status"],
            "next_due": nd, "category_id": s.get("category_id"), "wallet_id": s.get("wallet_id"),
            "annual_cost_minor": s["amount_minor"] * yearly[s["cadence"]], "price_history": s.get("price_history", []),
            "usage": s.get("usage"), "last_charged": last["date"] if last else None, "charged_after_cancel": charged_after,
            "trial_ends": s.get("trial_ends"), "notes": s.get("notes"),
            "cancel_note": "Cancel with the provider directly. FINORA only tracks the status you set.",
        })
    active = [s for s in out if s["status"] == "active"]
    return {"subscriptions": out, "monthly_total_minor": round(sum(s["annual_cost_minor"] for s in active) / 12),
            "annual_total_minor": sum(s["annual_cost_minor"] for s in active),
            "low_usage": [s["id"] for s in active if s.get("usage") in ("rarely", "never")]}
