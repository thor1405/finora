"""Simulations on a "digital twin" of the user's finances.

The twin is built only from the user's own records: average monthly income and
spending over recent complete months, liquid money, debts and goals. Every
output is an estimate with its assumptions listed. Nothing here gives
investment advice or moves money.
"""

from __future__ import annotations

import re
import statistics
from datetime import date
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.core.money import Money
from app.services import forecast, txview
from app.services.users import base_currency, preferences

PRESETS = {
    "job_loss_3": {"label": "Lose income for 3 months", "changes": [{"type": "income_pause", "months": 3}]},
    "job_loss_6": {"label": "Lose income for 6 months", "changes": [{"type": "income_pause", "months": 6}]},
    "income_cut_30": {"label": "Income falls 30%", "changes": [{"type": "income_change", "pct": -30}]},
    "medical": {"label": "Medical emergency", "changes": [{"type": "one_time", "amount_months_of_spend": 2, "month": 1}]},
    "inflation_spike": {"label": "Prices rise 10%", "changes": [{"type": "expense_change", "pct": 10}]},
    "rate_hike": {"label": "Loan rates up 2 points", "changes": [{"type": "rate_change", "points": 2}]},
}


def twin(db: Database, user: dict[str, Any], months: int = 6) -> dict[str, Any]:
    uid = user["_id"]
    labels, spend, earn = forecast.monthly_series(db, uid, months=months)
    liquid, estimated = forecast._liquid_balance(db, user)  # noqa: SLF001
    from app.services.ledger import balances_in_base

    nw = balances_in_base(db, user)
    debts = list(db.debts.find({"user_id": uid, "closed": {"$ne": True}}))
    by_cat: dict[str, int] = {}
    if labels:
        flows = txview.load(db, uid, labels[0] + "-01", txview.month_bounds(date.fromisoformat(labels[-1] + "-01"))[1].isoformat())
        for r in flows.spend_rows():
            key = flows.top_category(r["category_id"]) or "uncategorised"
            by_cat[key] = by_cat.get(key, 0) + r["spend"]
        by_cat = {k: round(v / len(labels)) for k, v in by_cat.items()}
    return {
        "currency": base_currency(user), "months_of_history": len(labels),
        "monthly_income_minor": round(statistics.fmean(earn)) if earn else 0,
        "monthly_spend_minor": round(statistics.fmean(spend)) if spend else 0,
        "liquid_minor": liquid, "net_worth_minor": nw["total_minor"], "liabilities_minor": nw["liabilities_minor"],
        "debts": [{"id": d["_id"], "name": d["name"], "balance_minor": d["balance_minor"], "annual_rate_pct": d.get("annual_rate_pct", 0),
                   "min_payment_minor": d.get("min_payment_minor", 0)} for d in debts],
        "category_monthly_minor": by_cat, "converted": estimated,
        "ready": len(labels) >= 1 and bool(earn and sum(earn)),
    }


def _require(t: dict[str, Any]) -> None:
    if not t["ready"]:
        raise AppError("insufficient_data", "Log at least one complete month of income and spending to run simulations.", 422)


def project(t: dict[str, Any], changes: list[dict[str, Any]], months: int = 24, annual_return_pct: float = 0.0) -> dict[str, Any]:
    """Month-by-month liquid balance under a set of changes (debt minimums are part of spending)."""
    months = max(1, min(months, 360))
    income, spend = t["monthly_income_minor"], t["monthly_spend_minor"]
    bal = t["liquid_minor"]
    r = annual_return_pct / 1200
    series, lowest, runway_out = [], bal, None
    for m in range(1, months + 1):
        inc, out = income, spend
        for c in changes:
            ctype = c["type"]
            start = c.get("start_month", 1)
            active = m >= start and (c.get("months") is None or m < start + c["months"]) if ctype != "one_time" else False
            if ctype == "income_change" and active:
                inc += round(income * c.get("pct", 0) / 100) + c.get("amount_minor", 0)
            elif ctype == "income_pause" and m >= start and m < start + c.get("months", 3):
                inc = 0
            elif ctype == "expense_change" and active:
                base = t["category_monthly_minor"].get(c["category_id"], 0) if c.get("category_id") else spend
                out += round(base * c.get("pct", 0) / 100) + c.get("amount_minor", 0)
            elif ctype == "new_recurring" and active:
                out += c["amount_minor"]
            elif ctype == "cancel_recurring" and active:
                out -= c["amount_minor"]
            elif ctype == "one_time" and m == c.get("month", 1):
                amt = c.get("amount_minor")
                if amt is None:
                    amt = round(spend * c.get("amount_months_of_spend", 1))
                out += amt
            elif ctype == "rate_change":
                out += sum(round(d["balance_minor"] * c.get("points", 0) / 1200) for d in t["debts"])
        bal = round(bal * (1 + r)) + inc - out
        series.append({"month": m, "balance_minor": bal, "income_minor": inc, "spend_minor": out})
        lowest = min(lowest, bal)
        if runway_out is None and bal < 0:
            runway_out = m
    return {"series": series, "end_balance_minor": bal, "lowest_balance_minor": lowest, "runs_out_in_month": runway_out}


def what_if(db: Database, user: dict[str, Any], changes: list[dict[str, Any]], months: int = 24, annual_return_pct: float = 0.0) -> dict[str, Any]:
    t = twin(db, user)
    _require(t)
    base = project(t, [], months, annual_return_pct)
    scen = project(t, changes, months, annual_return_pct)
    return {"twin": t, "baseline": base, "scenario": scen, "difference_minor": scen["end_balance_minor"] - base["end_balance_minor"],
            "assumptions": [f"Income and spending continue at your {t['months_of_history']}-month average unless changed.",
                            f"Savings grow at {annual_return_pct}% a year." if annual_return_pct else "Savings earn no return.",
                            "Values are estimates in your base currency."], "kind": "estimate"}


def stress_test(db: Database, user: dict[str, Any], preset_ids: list[str] | None = None) -> dict[str, Any]:
    t = twin(db, user)
    _require(t)
    results = []
    for pid in preset_ids or list(PRESETS):
        if pid not in PRESETS:
            raise AppError("unknown_scenario", f"Unknown scenario '{pid}'.", 422)
        res = project(t, PRESETS[pid]["changes"], 12)
        results.append({"id": pid, "label": PRESETS[pid]["label"], "survives_12_months": res["runs_out_in_month"] is None,
                        "runs_out_in_month": res["runs_out_in_month"], "lowest_balance_minor": res["lowest_balance_minor"],
                        "series": res["series"]})
    runway = None if t["monthly_spend_minor"] <= 0 else round(t["liquid_minor"] / t["monthly_spend_minor"], 1)
    passed = sum(1 for r in results if r["survives_12_months"])
    return {"runway_months_without_income": runway, "scenarios": results, "resilience_pct": round(passed / len(results) * 100),
            "assumptions": ["Liquid wallets only (cash, bank, UPI, savings).", "Your recent monthly averages continue otherwise."],
            "kind": "estimate"}


def freedom(db: Database, user: dict[str, Any], annual_return_pct: float = 6.0, monthly_saving_minor: int | None = None) -> dict[str, Any]:
    """Financial-independence countdown: when invested savings could cover your spending."""
    from app.services import debts

    t = twin(db, user)
    _require(t)
    prefs = preferences(user)
    annual_spend = t["monthly_spend_minor"] * 12
    target = annual_spend * prefs["fi_multiple"]
    saving = monthly_saving_minor if monthly_saving_minor is not None else max(t["monthly_income_minor"] - t["monthly_spend_minor"], 0)
    pot = max(t["net_worth_minor"], 0)
    r = annual_return_pct / 1200
    months = 0
    while pot < target and months < 1200:
        pot = pot * (1 + r) + saving
        months += 1
    reachable = pot >= target
    fi_date = txview.add_months(date.today().replace(day=1), months).strftime("%Y-%m") if reachable else None
    ef_target = t["monthly_spend_minor"] * prefs["emergency_fund_months"]
    ef_months = 0 if t["liquid_minor"] >= ef_target else (None if saving <= 0 else -(-(ef_target - t["liquid_minor"]) // saving))
    debt_plan = debts.strategy(list(db.debts.find({"user_id": user["_id"], "closed": {"$ne": True}})), "avalanche") if t["debts"] else None
    return {
        "fi_target_minor": target, "fi_multiple": prefs["fi_multiple"], "current_minor": max(t["net_worth_minor"], 0),
        "monthly_saving_minor": saving, "annual_return_pct": annual_return_pct, "months_to_fi": months if reachable else None,
        "fi_month": fi_date, "progress_pct": round(max(t["net_worth_minor"], 0) / target * 100, 1) if target else None,
        "emergency_fund": {"target_minor": ef_target, "months_to_ready": ef_months},
        "debt_free_month": debt_plan["debt_free_month"] if debt_plan else None,
        "assumptions": [f"Spending stays at {Money(t['monthly_spend_minor'], t['currency']).format()} a month (today's money).",
                        f"Investments return {annual_return_pct}% a year after inflation (an assumption, not a promise).",
                        f"Independence = {prefs['fi_multiple']}× annual spending."],
        "kind": "estimate",
    }


def affordability(db: Database, user: dict[str, Any], price_minor: int, monthly_cost_minor: int = 0, on: str | None = None) -> dict[str, Any]:
    t = twin(db, user)
    prefs = preferences(user)
    reasons, score = [], 100
    liquid_after = t["liquid_minor"] - price_minor
    ef_target = t["monthly_spend_minor"] * prefs["emergency_fund_months"]
    income = t["monthly_income_minor"]
    if price_minor > t["liquid_minor"]:
        score -= 60
        reasons.append("It costs more than the money you have in liquid wallets.")
    elif liquid_after < ef_target:
        short = ef_target - max(liquid_after, 0)
        score -= 30 if liquid_after > ef_target / 2 else 45
        reasons.append(f"It would leave your emergency fund {Money(short, t['currency']).format()} short of "
                       f"{prefs['emergency_fund_months']} months of spending.")
    if income > 0:
        share = price_minor / income
        if share > 1:
            score -= 15
            reasons.append(f"It's {share:.1f}× your monthly income.")
        reasons.append(f"About {price_minor / (income / 22):.0f} working days of income.")
    if monthly_cost_minor and income:
        free = income - t["monthly_spend_minor"]
        if monthly_cost_minor > free:
            score -= 30
            reasons.append("The monthly cost is more than you currently save each month.")
        elif monthly_cost_minor > free / 2:
            score -= 15
            reasons.append("The monthly cost would use more than half of what you save each month.")
    proj = forecast.cash_projection(db, user, days=45)
    if proj["shortage_date"]:
        score -= 10
        reasons.append(f"Your cash projection already dips below zero around {proj['shortage_date']}.")
    goals_behind = db.goals.count_documents({"user_id": user["_id"], "archived": {"$ne": True}, "completed_at": None})
    if goals_behind and liquid_after < ef_target:
        reasons.append("Buying now may delay your savings goals.")
    score = max(0, min(100, score))
    verdict = "comfortable" if score >= 75 else "stretch" if score >= 45 else "not_now"
    return {"price_minor": price_minor, "monthly_cost_minor": monthly_cost_minor, "affordability_index": score, "verdict": verdict,
            "liquid_after_minor": liquid_after, "emergency_fund_target_minor": ef_target, "reasons": reasons,
            "kind": "estimate", "data_months": t["months_of_history"]}


def evaluate_purchase(db: Database, user: dict[str, Any], name: str, price_minor: int, expected_uses: int | None = None,
                      years: int = 5, annual_return_pct: float = 6.0, monthly_cost_minor: int = 0) -> dict[str, Any]:
    aff = affordability(db, user, price_minor, monthly_cost_minor)
    fv = round(price_minor * (1 + annual_return_pct / 100) ** years)
    similar = db.transactions.count_documents({"user_id": user["_id"], "kind": "expense",
                                               "description": {"$regex": f"^{re.escape(name[:30])}", "$options": "i"}})
    tips = []
    if aff["verdict"] != "comfortable":
        tips.append("Add it to your wishlist and wait 30 days; if you still want it, revisit.")
    if expected_uses:
        tips.append(f"Cost per use: {Money(round(price_minor / expected_uses), base_currency(user)).format()}.")
    if similar:
        tips.append(f"You've bought something with a similar name {similar} time(s) before.")
    return {"name": name, **aff, "cost_per_use_minor": round(price_minor / expected_uses) if expected_uses else None,
            "opportunity_cost": {"years": years, "annual_return_pct": annual_return_pct, "future_value_minor": fv,
                                 "note": "What the money might grow to if invested instead (assumed return, not a promise)."},
            "suggestions": tips}
