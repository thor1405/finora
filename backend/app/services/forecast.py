"""Forecasting: monthly spending/income models chosen by backtest, plus a day-by-day cash projection.

Models (numpy only, deterministic):
  * mean      – average of the last 6 months
  * trend     – least-squares linear trend over the history
  * smoothing – Holt's linear exponential smoothing (alpha 0.5, beta 0.2)
Each is backtested one step ahead over the most recent months; the lowest mean
absolute error wins. The 80% interval comes from that model's backtest errors.
With fewer than four complete months we say so instead of guessing.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

import numpy as np
from pymongo.database import Database

from app.services import txview
from app.services.users import base_currency

MIN_MONTHS = 4
LIQUID_KINDS = ("cash", "bank", "upi", "debit_card", "digital_wallet", "savings")


def monthly_series(db: Database, uid: str, months: int = 24, today: date | None = None) -> tuple[list[str], list[int], list[int]]:
    today = today or date.today()
    end = today.replace(day=1) - timedelta(days=1)  # last complete month
    first_txn = db.transactions.find_one({"user_id": uid}, sort=[("date", 1)])
    if not first_txn:
        return [], [], []
    start = max(txview.add_months(end.replace(day=1), -(months - 1)), date.fromisoformat(first_txn["date"]).replace(day=1))
    if start > end:
        return [], [], []
    flows = txview.load(db, uid, start.isoformat(), end.isoformat())
    labels = txview.months_between(start, end)
    spend, earn = defaultdict(int), defaultdict(int)
    for r in flows.rows:
        spend[r["date"][:7]] += r["spend"]
        earn[r["date"][:7]] += r["earn"]
    return labels, [spend[m] for m in labels], [earn[m] for m in labels]


def _predict(model: str, hist: np.ndarray) -> float:
    if model == "mean":
        return float(hist[-6:].mean())
    if model == "trend":
        if len(hist) < 3:
            return float(hist.mean())
        x = np.arange(len(hist))
        slope, intercept = np.polyfit(x, hist, 1)
        return float(max(slope * len(hist) + intercept, 0))
    level, trend = float(hist[0]), 0.0
    for v in hist[1:]:
        prev = level
        level = 0.5 * v + 0.5 * (level + trend)
        trend = 0.2 * (level - prev) + 0.8 * trend
    return float(max(level + trend, 0))


def fit(values: list[int], horizon: int = 3) -> dict[str, Any]:
    if len(values) < MIN_MONTHS:
        return {"status": "insufficient_data", "months_available": len(values), "months_needed": MIN_MONTHS}
    y = np.array(values, dtype=float)
    folds = min(6, len(y) - 3)
    scores: dict[str, tuple[float, list[float]]] = {}
    for model in ("mean", "trend", "smoothing"):
        errs = [y[i] - _predict(model, y[:i]) for i in range(len(y) - folds, len(y))]
        scores[model] = (float(np.mean(np.abs(errs))), errs)
    best = min(scores, key=lambda m: scores[m][0])
    mae, errs = scores[best]
    spread = float(np.std(errs)) * 1.2816 if len(errs) > 1 else mae
    preds, hist = [], y.copy()
    for _ in range(horizon):
        p = _predict(best, hist)
        preds.append(p)
        hist = np.append(hist, p)
    widen = [spread * np.sqrt(i + 1) for i in range(horizon)]
    mean_level = float(np.mean(y[-6:])) or 1.0
    return {
        "status": "ok", "model": best, "backtest_mae_minor": round(mae), "backtest_mape_pct": round(mae / mean_level * 100, 1),
        "points": [{"value": round(p), "low": round(max(p - w, 0)), "high": round(p + w)} for p, w in zip(preds, widen, strict=True)],
        "models_compared": {m: round(s[0]) for m, s in scores.items()},
    }


def monthly_forecast(db: Database, user: dict[str, Any], horizon: int = 3) -> dict[str, Any]:
    labels, spend, earn = monthly_series(db, user["_id"])
    next_months = [txview.add_months(date.today().replace(day=1), i).strftime("%Y-%m") for i in range(horizon)]
    s, e = fit(spend, horizon), fit(earn, horizon)
    for res in (s, e):
        for p, m in zip(res.get("points", []), next_months, strict=False):
            p["month"] = m
    return {"currency": base_currency(user), "history": [{"month": m, "expense": a, "income": b} for m, a, b in zip(labels, spend, earn, strict=True)],
            "expense": s, "income": e, "interval": "80%", "kind": "estimate"}


def _liquid_balance(db: Database, user: dict[str, Any]) -> tuple[int, bool]:
    from app.services.ledger import balances_in_base

    data = balances_in_base(db, user)
    total = sum(w["base_balance_minor"] or 0 for w in data["wallets"] if w["kind"] in LIQUID_KINDS)
    return total, data["estimated"]


def _scheduled(db: Database, user: dict[str, Any], start: date, end: date) -> tuple[dict[str, int], set[str]]:
    """Known future flows by date (positive in, negative out) and the merchant keys they cover."""
    from app.services import recurring, subscriptions

    uid = user["_id"]
    by_day: dict[str, int] = defaultdict(int)
    keys: set[str] = set()
    for r in db.recurring.find({"user_id": uid, "active": True}):
        if r["kind"] == "transfer":
            continue
        sign = 1 if r["kind"] == "income" else -1
        for d in recurring.occurrences(r, start, end):
            by_day[d.isoformat()] += sign * r["amount_minor"]
        if r.get("merchant"):
            from app.services.ledger import normalize_merchant

            keys.add(normalize_merchant(r["merchant"]) or "")
    for s in subscriptions.overview(db, user)["subscriptions"]:
        if s["status"] != "active" or not s["next_due"]:
            continue
        d = date.fromisoformat(s["next_due"])
        while d <= end:
            if d >= start:
                by_day[d.isoformat()] -= s["amount_minor"]
            d = subscriptions.next_date(d, s["cadence"])
    for s in db.subscriptions.find({"user_id": uid, "status": "active"}, {"merchant_key": 1}):
        keys.add(s.get("merchant_key") or "")
    import calendar

    for debt in db.debts.find({"user_id": uid, "closed": {"$ne": True}, "due_day": {"$ne": None}}):
        cur = start.replace(day=1)
        while cur <= end:
            d = cur.replace(day=min(int(debt["due_day"]), calendar.monthrange(cur.year, cur.month)[1]))
            if start <= d <= end:
                by_day[d.isoformat()] -= debt.get("min_payment_minor", 0)
            cur = txview.add_months(cur, 1)
    return by_day, keys


def cash_projection(db: Database, user: dict[str, Any], days: int = 60, buffer_minor: int = 0) -> dict[str, Any]:
    """Day-by-day projection of liquid money: scheduled flows plus typical day-to-day spending by weekday."""
    uid = user["_id"]
    today = date.today()
    hist_start = today - timedelta(days=90)
    flows = txview.load(db, uid, hist_start.isoformat(), (today - timedelta(days=1)).isoformat())
    end = today + timedelta(days=days)
    scheduled, covered = _scheduled(db, user, today + timedelta(days=1), end)
    weekday_total, weekday_count = defaultdict(int), defaultdict(int)
    d = hist_start
    while d < today:
        weekday_count[d.weekday()] += 1
        d += timedelta(days=1)
    for r in flows.spend_rows():
        if r["merchant_key"] in covered:
            continue
        weekday_total[date.fromisoformat(r["date"]).weekday()] += r["spend"]
    daily = {wd: weekday_total[wd] / weekday_count[wd] if weekday_count[wd] else 0 for wd in range(7)}
    balance, estimated = _liquid_balance(db, user)
    start_balance = balance
    series, shortage, low_point = [], None, (balance, today.isoformat())
    for i in range(1, days + 1):
        d = today + timedelta(days=i)
        balance += scheduled.get(d.isoformat(), 0) - round(daily[d.weekday()])
        series.append({"date": d.isoformat(), "balance": balance, "scheduled": scheduled.get(d.isoformat(), 0)})
        if balance < low_point[0]:
            low_point = (balance, d.isoformat())
        if shortage is None and balance < buffer_minor:
            shortage = d.isoformat()
    return {"currency": base_currency(user), "starting_balance_minor": start_balance,
            "series": series, "shortage_date": shortage, "lowest_balance_minor": low_point[0], "lowest_on": low_point[1],
            "typical_daily_spend_minor": round(sum(daily.values()) / 7), "history_days": 90,
            "kind": "estimate", "converted": estimated,
            "basis": "Scheduled recurring items, subscriptions and loan minimums, plus your average spending per weekday over the last 90 days."}


def month_end(db: Database, user: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    ms, me = txview.month_bounds(today)
    so_far = txview.load(db, user["_id"], ms.isoformat(), today.isoformat())
    remaining_days = (me - today).days
    proj = cash_projection(db, user, days=max(remaining_days, 1))
    scheduled_out = sum(-p["scheduled"] for p in proj["series"] if p["scheduled"] < 0 and p["date"] <= me.isoformat())
    scheduled_in = sum(p["scheduled"] for p in proj["series"] if p["scheduled"] > 0 and p["date"] <= me.isoformat())
    projected_spend = so_far.spend + proj["typical_daily_spend_minor"] * remaining_days + scheduled_out
    end_balance = next((p["balance"] for p in proj["series"] if p["date"] == me.isoformat()), proj["starting_balance_minor"])
    has_history = db.transactions.count_documents({"user_id": user["_id"], "date": {"$lt": ms.isoformat()}}, limit=1) > 0
    return {"month": ms.strftime("%Y-%m"), "spent_so_far_minor": so_far.spend, "income_so_far_minor": so_far.earn,
            "projected_spend_minor": projected_spend, "expected_income_remaining_minor": scheduled_in,
            "projected_end_balance_minor": end_balance, "days_left": remaining_days, "shortage_date": proj["shortage_date"],
            "confidence": "low" if not has_history else "medium", "kind": "estimate"}
