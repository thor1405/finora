"""Budgets: category, envelope, zero-based and 50/30/20 methods, with rollover.

A budget covers one or more categories (or a category *group* for 50/30/20)
for a monthly or weekly period. Status is computed live from the ledger.
"""

from __future__ import annotations

import calendar
import math
import statistics
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.core.money import get_currency
from app.db.mongo import new_id, utcnow
from app.services import txview
from app.services.users import base_currency

METHODS = ("category", "envelope", "zero_based", "fifty_thirty_twenty")
GROUP_SPLIT = {"needs": 50, "wants": 30, "savings": 20}


def _period(b: dict[str, Any], today: date) -> tuple[date, date]:
    if b.get("period") == "weekly":
        s = today - timedelta(days=today.weekday())
        return s, s + timedelta(days=6)
    return txview.month_bounds(today)


def _matches(b: dict[str, Any], row: dict[str, Any], flows: txview.Flows) -> bool:
    if b.get("group"):
        cat = flows.categories.get(row["category_id"] or "", {})
        return cat.get("group", "wants") == b["group"]
    ids = set(b.get("category_ids") or [])
    if not ids:
        return True  # an overall budget
    return row["category_id"] in ids or flows.top_category(row["category_id"]) in ids


def _spent(b: dict[str, Any], flows: txview.Flows) -> int:
    return sum(r["spend"] for r in flows.spend_rows() if _matches(b, r, flows))


def get(db: Database, uid: str, bid: str) -> dict[str, Any]:
    b = db.budgets.find_one({"_id": bid, "user_id": uid})
    if not b:
        raise AppError("not_found", "Budget not found.", 404)
    return b


def _validate(db: Database, uid: str, data: dict[str, Any]) -> None:
    if data.get("method", "category") not in METHODS:
        raise AppError("invalid_method", "Unknown budget method.", 422)
    for cid in data.get("category_ids") or []:
        cat = db.categories.find_one({"_id": cid, "user_id": uid})
        if not cat or cat["kind"] != "expense":
            raise AppError("invalid_category", "Budgets can only include your expense categories.", 422)
    if data.get("group") and data["group"] not in GROUP_SPLIT:
        raise AppError("invalid_group", "Group must be needs, wants or savings.", 422)


def create(db: Database, user: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    _validate(db, user["_id"], data)
    doc = {"_id": new_id(), "user_id": user["_id"], "method": "category", "period": "monthly", "rollover": False,
           "alert_pct": 80, "category_ids": [], "group": None, "currency": base_currency(user),
           "start_month": date.today().strftime("%Y-%m"), "archived": False, "created_at": utcnow(), **data}
    db.budgets.insert_one(doc)
    return doc


def update(db: Database, uid: str, bid: str, patch: dict[str, Any]) -> dict[str, Any]:
    get(db, uid, bid)
    _validate(db, uid, patch)
    db.budgets.update_one({"_id": bid}, {"$set": patch})
    return get(db, uid, bid)


def delete(db: Database, uid: str, bid: str) -> None:
    get(db, uid, bid)
    db.budgets.delete_one({"_id": bid})


def _rollover(db: Database, uid: str, b: dict[str, Any], month_start: date) -> int:
    """Unused (or overspent) amounts from previous months since the budget started, max 12 months."""
    if not b.get("rollover") or b.get("period") == "weekly":
        return 0
    start = date.fromisoformat(b.get("start_month", month_start.strftime("%Y-%m")) + "-01")
    first = max(start, txview.add_months(month_start, -12))
    if first >= month_start:
        return 0
    flows = txview.load(db, uid, first.isoformat(), (month_start - timedelta(days=1)).isoformat())
    by_month: dict[str, int] = defaultdict(int)
    for r in flows.spend_rows():
        if _matches(b, r, flows):
            by_month[r["date"][:7]] += r["spend"]
    carry = 0
    for m in txview.months_between(first, month_start - timedelta(days=1)):
        carry += b["limit_minor"] - by_month.get(m, 0)
    return carry


def budget_status(db: Database, user: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    uid = user["_id"]
    budgets = list(db.budgets.find({"user_id": uid, "archived": {"$ne": True}}).sort("created_at", 1))
    ms, me = txview.month_bounds(today)
    flows = txview.load(db, uid, (ms - timedelta(days=6)).isoformat(), me.isoformat())
    out = []
    for b in budgets:
        ps, pe = _period(b, today)
        period_flows = txview.Flows([r for r in flows.rows if ps.isoformat() <= r["date"] <= pe.isoformat()],
                                    categories=flows.categories)
        spent = _spent(b, period_flows)
        carry = _rollover(db, uid, b, ms)
        available = b["limit_minor"] + carry
        elapsed = (min(today, pe) - ps).days + 1
        total_days = (pe - ps).days + 1
        projected = round(spent / elapsed * total_days) if elapsed > 0 else spent
        pct = round(spent / available * 100, 1) if available > 0 else (100.0 if spent else 0.0)
        status = "over" if spent > available else "warning" if pct >= b.get("alert_pct", 80) else "ok"
        if status == "ok" and projected > available:
            status = "at_risk"
        out.append({
            "id": b["_id"], "name": b["name"], "method": b.get("method"), "period": b.get("period"),
            "category_ids": b.get("category_ids") or [], "group": b.get("group"), "limit_minor": b["limit_minor"],
            "rollover_minor": carry, "available_minor": available, "spent_minor": spent,
            "remaining_minor": available - spent, "used_pct": pct, "projected_minor": projected, "status": status,
            "alert_pct": b.get("alert_pct", 80), "rollover": b.get("rollover", False),
            "daily_allowance_minor": max(available - spent, 0) // max((pe - today).days + 1, 1),
            "period_start": ps.isoformat(), "period_end": pe.isoformat(),
        })
    income = txview.load(db, uid, ms.isoformat(), me.isoformat()).earn
    assigned = sum(b["limit_minor"] for b in budgets if b.get("period", "monthly") == "monthly")
    return {"currency": base_currency(user), "month": ms.strftime("%Y-%m"), "budgets": out, "income_minor": income,
            "assigned_minor": assigned, "unassigned_minor": income - assigned,
            "zero_based_balanced": any(b.get("method") == "zero_based" for b in budgets) and income == assigned}


def history(db: Database, user: dict[str, Any], bid: str, months: int = 6) -> list[dict[str, Any]]:
    b = get(db, user["_id"], bid)
    start = txview.add_months(date.today().replace(day=1), -(months - 1))
    flows = txview.load(db, user["_id"], start.isoformat(), date.today().isoformat())
    by_month: dict[str, int] = defaultdict(int)
    for r in flows.spend_rows():
        if _matches(b, r, flows):
            by_month[r["date"][:7]] += r["spend"]
    return [{"month": m, "limit_minor": b["limit_minor"], "spent_minor": by_month.get(m, 0)}
            for m in txview.months_between(start, date.today())]


def _round_up(v: int, step: int) -> int:
    return int(math.ceil(v / step) * step) if v > 0 else 0


def suggestions(db: Database, user: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-category suggestions from the median of the last three complete months."""
    first = txview.add_months(date.today().replace(day=1), -3)
    last = date.today().replace(day=1) - timedelta(days=1)
    flows = txview.load(db, user["_id"], first.isoformat(), last.isoformat())
    per: dict[str | None, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in flows.spend_rows():
        per[flows.top_category(r["category_id"])][r["date"][:7]] += r["spend"]
    months = txview.months_between(first, last)
    step = 10 ** get_currency(base_currency(user)).exponent * 10  # round up to 10 currency units
    out = []
    for cid, m in per.items():
        series = [m.get(x, 0) for x in months]
        med = statistics.median(series)
        if med <= 0:
            continue
        out.append({"category_id": cid, "name": flows.category_name(cid), "suggested_limit_minor": _round_up(int(med * 1.05), step),
                    "median_minor": int(med), "months": dict(zip(months, series, strict=True)),
                    "basis": "Median of your last 3 complete months, plus 5% headroom."})
    return sorted(out, key=lambda x: -x["median_minor"])


def setup_fifty_thirty_twenty(db: Database, user: dict[str, Any], monthly_income_minor: int | None = None) -> list[dict[str, Any]]:
    if monthly_income_minor is None:
        first = txview.add_months(date.today().replace(day=1), -3)
        flows = txview.load(db, user["_id"], first.isoformat(), (date.today().replace(day=1) - timedelta(days=1)).isoformat())
        monthly_income_minor = flows.earn // 3
    if monthly_income_minor <= 0:
        raise AppError("income_required", "Enter your monthly income (no income recorded in the last 3 months).", 422)
    db.budgets.update_many({"user_id": user["_id"], "method": "fifty_thirty_twenty"}, {"$set": {"archived": True}})
    created = []
    for group, pct in GROUP_SPLIT.items():
        created.append(create(db, user, {"name": f"{group.title()} ({pct}%)", "method": "fifty_thirty_twenty", "group": group,
                                         "limit_minor": monthly_income_minor * pct // 100}))
    return created


def days_in_month(d: date) -> int:
    return calendar.monthrange(d.year, d.month)[1]
