"""Dashboard summary, daily briefing and weekly review, all from the user's own data."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.core.money import Money
from app.services import txview
from app.services.users import base_currency, preferences


def _fmt(user: dict[str, Any], minor: int) -> str:
    return Money(minor, base_currency(user)).format()


def daily(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    from app.services import budgets, forecast, recurring

    uid = user["_id"]
    today = date.today()
    y = today - timedelta(days=1)
    yflows = txview.load(db, uid, y.isoformat(), y.isoformat())
    ms, _ = txview.month_bounds(today)
    mtd = txview.load(db, uid, ms.isoformat(), today.isoformat())
    pms = txview.add_months(ms, -1)
    pmtd = txview.load(db, uid, pms.isoformat(), txview.add_months(today, -1).isoformat())
    lines = []
    lines.append(f"Yesterday you spent {_fmt(user, yflows.spend)}." if yflows.spend else "No spending logged yesterday.")
    if pmtd.spend:
        diff = mtd.spend - pmtd.spend
        lines.append(f"This month so far: {_fmt(user, mtd.spend)}, {_fmt(user, abs(diff))} {'more' if diff > 0 else 'less'} than at this point last month.")
    elif mtd.spend:
        lines.append(f"This month so far: {_fmt(user, mtd.spend)}.")
    due = [e for e in recurring.upcoming(db, uid, 2) if e["kind"] != "income"]
    if due:
        lines.append("Coming up: " + ", ".join(f"{e['title']} ({e['date']})" for e in due[:3]) + ".")
    over = [b for b in budgets.budget_status(db, user)["budgets"] if b["status"] in ("over", "warning")]
    if over:
        lines.append(f"{len(over)} budget{'s' if len(over) > 1 else ''} need attention: " + ", ".join(b["name"] for b in over[:3]) + ".")
    proj = forecast.cash_projection(db, user, days=14)
    if proj["shortage_date"]:
        lines.append(f"Heads-up: cash may run short around {proj['shortage_date']} (estimate).")
    return {"title": f"Your briefing for {today.strftime('%a %d %b')}", "lines": lines, "date": today.isoformat()}


def weekly(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    uid = user["_id"]
    today = date.today()
    cur = txview.load(db, uid, (today - timedelta(days=7)).isoformat(), (today - timedelta(days=1)).isoformat())
    prev = txview.load(db, uid, (today - timedelta(days=14)).isoformat(), (today - timedelta(days=8)).isoformat())
    lines = [f"Last 7 days: spent {_fmt(user, cur.spend)}, earned {_fmt(user, cur.earn)}."]
    if prev.spend:
        pct = (cur.spend - prev.spend) / prev.spend * 100
        lines.append(f"That's {abs(pct):.0f}% {'more' if pct > 0 else 'less'} than the week before.")
    cats = Counter()
    for r in cur.spend_rows():
        cats[cur.category_name(cur.top_category(r["category_id"]))] += r["spend"]
    if cats:
        name, v = cats.most_common(1)[0]
        lines.append(f"Biggest category: {name} ({_fmt(user, v)}).")
    big = max(cur.spend_rows(), key=lambda r: r["spend"], default=None)
    if big:
        lines.append(f"Largest expense: {big['merchant'] or big['description']} ({_fmt(user, big['spend'])}).")
    return {"title": "Your weekly review", "lines": lines, "transactions": len(cur.rows)}


def dashboard(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    from app.services import analytics, budgets, forecast, goals, health, ledger, recurring, subscriptions

    uid = user["_id"]
    ctx = analytics.build_ctx(db, user, "month")
    ov = analytics.overview(ctx)
    bal = ledger.balances_in_base(db, user)
    liquid, _ = forecast._liquid_balance(db, user)  # noqa: SLF001
    labels, spend, _earn = forecast.monthly_series(db, uid, 3)
    avg_spend = round(sum(spend) / len(spend)) if spend else 0
    ef_target = preferences(user)["emergency_fund_months"]
    bstat = budgets.budget_status(db, user)
    upcoming = recurring.upcoming(db, uid, 14)
    for s in subscriptions.overview(db, user)["subscriptions"]:
        if s["status"] == "active" and s["next_due"] and s["next_due"] <= (date.today() + timedelta(days=14)).isoformat():
            upcoming.append({"date": s["next_due"], "type": "subscription", "id": s["id"], "title": s["name"], "kind": "expense",
                             "amount_minor": s["amount_minor"]})
    debts_total = sum(d["balance_minor"] for d in db.debts.find({"user_id": uid, "closed": {"$ne": True}}, {"balance_minor": 1}))
    insights = []
    if ov["expense_change_pct"] is not None and abs(ov["expense_change_pct"]) >= 10:
        insights.append({"tone": "warning" if ov["expense_change_pct"] > 0 else "positive",
                         "text": f"Spending is {abs(ov['expense_change_pct']):.0f}% {'higher' if ov['expense_change_pct'] > 0 else 'lower'} than last month."})
    cats = analytics.compute(ctx, ["category_comparison"])[0]["data"]
    for c in cats[:5]:
        if c["change_pct"] is not None and c["change_pct"] >= 30 and c["current"] > 0:
            insights.append({"tone": "warning", "text": f"{c['name']} is up {c['change_pct']:.0f}% on last month."})
            break
    gl = goals.list_goals(db, user)["goals"]
    has_data = db.transactions.count_documents({"user_id": uid}, limit=1) > 0
    return {
        "currency": base_currency(user), "has_data": has_data, "overview": ov,
        "balances": {"total_minor": bal["total_minor"], "assets_minor": bal["assets_minor"], "liabilities_minor": bal["liabilities_minor"],
                     "liquid_minor": liquid, "estimated": bal["estimated"], "wallets": bal["wallets"]},
        "debts_minor": debts_total, "net_worth_minor": bal["total_minor"] - debts_total,
        "emergency_fund": {"months_covered": round(liquid / avg_spend, 1) if avg_spend else None, "target_months": ef_target},
        "budgets": {"items": bstat["budgets"][:6], "over": sum(1 for b in bstat["budgets"] if b["status"] == "over")},
        "upcoming": sorted(upcoming, key=lambda e: e["date"])[:8],
        "month_end": forecast.month_end(db, user) if has_data else None,
        "health": health.compute(db, user) if has_data else None,
        "goals": gl[:4], "insights": insights, "briefing": daily(db, user) if has_data else None,
        "recent": ledger.query_transactions(db, uid, limit=6)["items"],
    }
