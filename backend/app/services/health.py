"""Financial health score (0–100) built from transparent components.

Each component has a weight, a 0–1 score and an explanation. Components
without enough data are excluded and the remaining weights re-normalised, so
the score never rewards or punishes missing information. This is an
educational indicator, not a credit score or financial advice.
"""

from __future__ import annotations

import statistics
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.db.mongo import utcnow
from app.services import forecast
from app.services.users import preferences


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, v))


def compute(db: Database, user: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    from app.services import budgets, goals

    today = today or date.today()
    uid = user["_id"]
    labels, spend, earn = forecast.monthly_series(db, uid, months=6, today=today)
    comps: list[dict[str, Any]] = []

    def add(key: str, label: str, weight: int, score: float | None, detail: str, tip: str) -> None:
        comps.append({"key": key, "label": label, "weight": weight, "score": None if score is None else round(_clamp(score), 3),
                      "detail": detail, "tip": tip, "available": score is not None})

    recent_spend, recent_earn = spend[-3:], earn[-3:]
    if recent_earn and sum(recent_earn) > 0:
        rate = (sum(recent_earn) - sum(recent_spend)) / sum(recent_earn)
        add("savings_rate", "Savings rate", 20, rate / 0.2, f"You kept {rate * 100:.0f}% of income over the last {len(recent_earn)} months.",
            "Aim to keep at least 20% of what you earn.")
    else:
        add("savings_rate", "Savings rate", 20, None, "No income recorded in complete months yet.", "Log income to see this.")

    liquid, _ = forecast._liquid_balance(db, user)  # noqa: SLF001
    avg_spend = statistics.fmean(spend[-3:]) if spend else 0
    target = preferences(user)["emergency_fund_months"]
    if avg_spend > 0:
        months = liquid / avg_spend
        add("emergency_fund", "Emergency fund", 20, months / target, f"Your liquid money covers {months:.1f} months of spending (target {target}).",
            f"Build towards {target} months of expenses in easy-to-reach savings.")
    else:
        add("emergency_fund", "Emergency fund", 20, None, "Need at least one complete month of spending.", "Keep logging expenses.")

    debts = list(db.debts.find({"user_id": uid, "closed": {"$ne": True}}))
    monthly_income = statistics.fmean(recent_earn) if recent_earn else 0
    if debts and monthly_income > 0:
        dti = sum(d.get("min_payment_minor", 0) for d in debts) / monthly_income
        add("debt_load", "Debt load", 15, 1 - (dti - 0.1) / 0.4, f"Loan and card minimums take {dti * 100:.0f}% of monthly income.",
            "Keeping repayments under 30% of income leaves room for shocks.")
    elif monthly_income > 0:
        add("debt_load", "Debt load", 15, 1.0, "No debts recorded.", "Track any loans or cards so this stays accurate.")
    else:
        add("debt_load", "Debt load", 15, None, "Need income data.", "Log income to see this.")

    status = budgets.budget_status(db, user, today)["budgets"]
    if status:
        ok = sum(1 for b in status if b["status"] in ("ok", "warning"))
        add("budgets", "Budget discipline", 15, ok / len(status), f"{ok} of {len(status)} budgets are within their limit this period.",
            "Adjust limits that are always broken so they reflect reality.")
    else:
        add("budgets", "Budget discipline", 15, None, "No budgets set.", "Create a budget to track this.")

    if len(spend) >= 3 and statistics.fmean(spend) > 0:
        cv = statistics.pstdev(spend) / statistics.fmean(spend)
        add("stability", "Spending stability", 10, 1 - (cv - 0.1) / 0.5, f"Monthly spending varies by about {cv * 100:.0f}%.",
            "Steady spending makes planning easier; spread large purchases out.")
    else:
        add("stability", "Spending stability", 10, None, "Need three complete months.", "Keep logging.")

    if len(spend) >= 3 and sum(earn) > 0:
        net = [e - s for e, s in zip(earn, spend, strict=True)]
        positive = sum(1 for n in net if n >= 0) / len(net)
        add("cash_flow", "Positive cash flow", 10, positive, f"You spent less than you earned in {sum(1 for n in net if n >= 0)} of {len(net)} months.",
            "Months where spending exceeds income eat into savings.")
    else:
        add("cash_flow", "Positive cash flow", 10, None, "Need three complete months with income.", "Keep logging.")

    gl = goals.list_goals(db, user)["goals"]
    timed = [g for g in gl if g["status"] in ("on_track", "behind", "not_started", "completed")]
    if timed:
        good = sum(1 for g in timed if g["status"] in ("on_track", "completed"))
        add("goals", "Goal progress", 10, good / len(timed), f"{good} of {len(timed)} goals with deadlines are on track.",
            "Small automatic contributions keep goals moving.")
    else:
        add("goals", "Goal progress", 10, None, "No goals with deadlines.", "Set a goal with a target date.")

    avail = [c for c in comps if c["available"]]
    weight = sum(c["weight"] for c in avail)
    if weight < 30:
        return {"status": "insufficient_data", "score": None, "components": comps,
                "message": "Log at least a month of income and spending to get a health score.", "disclaimer": DISCLAIMER}
    score = round(sum(c["score"] * c["weight"] for c in avail) / weight * 100)
    band = "excellent" if score >= 80 else "good" if score >= 65 else "fair" if score >= 45 else "needs_attention"
    weakest = sorted(avail, key=lambda c: c["score"])[:2]
    return {"status": "ok", "score": score, "band": band, "components": comps, "coverage_pct": round(weight),
            "focus": [{"key": c["key"], "label": c["label"], "tip": c["tip"]} for c in weakest], "disclaimer": DISCLAIMER,
            "as_of": today.isoformat()}


DISCLAIMER = "An educational indicator from your own records, not a credit score or financial advice."


def snapshot(db: Database, user: dict[str, Any]) -> dict[str, Any] | None:
    result = compute(db, user)
    if result["status"] != "ok":
        return None
    month = date.today().strftime("%Y-%m")
    db.health_snapshots.update_one({"user_id": user["_id"], "month": month},
                                   {"$set": {"score": result["score"], "components": {c["key"]: c["score"] for c in result["components"]},
                                             "updated_at": utcnow()},
                                    "$setOnInsert": {"_id": f"{user['_id']}:{month}"}}, upsert=True)
    return result


def history(db: Database, uid: str) -> list[dict[str, Any]]:
    since = (date.today() - timedelta(days=730)).strftime("%Y-%m")
    return [{"month": s["month"], "score": s["score"], "components": s.get("components", {})}
            for s in db.health_snapshots.find({"user_id": uid, "month": {"$gte": since}}).sort("month", 1)]
