"""Money copilot: answers questions from deterministic tools over the user's data.

Every answer is split into ``facts`` (from records), ``estimates`` (projections,
clearly labelled) and ``suggestions``. When the user has consented and an AI
provider is configured, a model may *rephrase* the answer from those same
facts; otherwise the built-in wording is used.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.core.money import Money
from app.db.mongo import new_id, utcnow
from app.services import txview
from app.services.users import base_currency, preferences

PERIODS = [
    (r"\btoday\b|\baaj\b", "today"), (r"\byesterday\b|\bkal\b", "yesterday"), (r"\bthis week\b", "week"),
    (r"\blast week\b", "last_week"), (r"\blast month\b|\bpichle mahine\b", "last_month"), (r"\bthis year\b", "year"),
    (r"\blast year\b", "last_year"), (r"\blast 30 days\b", "last_30"), (r"\bthis month\b|\bis mahine\b", "month"),
]


def _period(text: str) -> tuple[str, date, date]:
    today = date.today()
    for pattern, key in PERIODS:  # noqa: B007 - key is used after the loop
        if re.search(pattern, text):
            break
    else:
        key = "month"
    if key == "today":
        return "today", today, today
    if key == "yesterday":
        y = today - timedelta(days=1)
        return "yesterday", y, y
    if key == "week":
        s = today - timedelta(days=today.weekday())
        return "this week", s, today
    if key == "last_week":
        s = today - timedelta(days=today.weekday() + 7)
        return "last week", s, s + timedelta(days=6)
    if key == "last_month":
        s, e = txview.month_bounds(txview.add_months(today.replace(day=1), -1))
        return "last month", s, e
    if key == "year":
        return "this year", date(today.year, 1, 1), today
    if key == "last_year":
        return "last year", date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if key == "last_30":
        return "the last 30 days", today - timedelta(days=29), today
    return "this month", today.replace(day=1), today


def _amount(text: str, currency: str) -> int | None:
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(k|lakh|lac|thousand|crore)?", text)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    v *= {"k": 1e3, "thousand": 1e3, "lakh": 1e5, "lac": 1e5, "crore": 1e7}.get((m.group(2) or "").lower(), 1)
    return Money.from_decimal(str(round(v, 2)), currency).minor


def answer(db: Database, user: dict[str, Any], question: str) -> dict[str, Any]:
    from app.services import budgets, debts, forecast, goals, health, ledger, simulate, subscriptions

    uid = user["_id"]
    cur = base_currency(user)
    q = question.lower().strip()

    def fmt(v: int) -> str:
        return Money(v, cur).format()

    facts: list[str] = []
    estimates: list[str] = []
    suggestions: list[str] = []
    tool = "help"
    data: dict[str, Any] = {}

    if re.search(r"\b(afford|buy|purchase|kharid)\b", q) and _amount(q, cur):
        tool = "affordability"
        price = _amount(q, cur) or 0
        r = simulate.affordability(db, user, price)
        data = r
        facts.append(f"Liquid money now: {fmt(r['liquid_after_minor'] + price)}.")
        estimates.append(f"Affordability index {r['affordability_index']}/100 ({r['verdict'].replace('_', ' ')}).")
        facts.extend(r["reasons"])
        if r["verdict"] != "comfortable":
            suggestions.append("Add it to your wishlist and revisit after 30 days.")
    elif re.search(r"\b(balance|net worth|how much (do i have|money)|paisa|kitna paisa)\b", q):
        tool = "balances"
        b = ledger.balances_in_base(db, user)
        data = {"total_minor": b["total_minor"], "wallets": [{"name": w["name"], "balance_minor": w["base_balance_minor"]} for w in b["wallets"]]}
        facts.append(f"Across your wallets: {fmt(b['total_minor'])}" + (" (converted figures are estimates)." if b["estimated"] else "."))
        for w in b["wallets"][:6]:
            if w["base_balance_minor"] is not None:
                facts.append(f"{w['name']}: {fmt(w['base_balance_minor'])}")
    elif re.search(r"\bbudget", q):
        tool = "budgets"
        st = budgets.budget_status(db, user)
        data = {"budgets": [{k: b[k] for k in ("name", "spent_minor", "available_minor", "status")} for b in st["budgets"]]}
        if not st["budgets"]:
            facts.append("You don't have any budgets yet.")
            suggestions.append("Open Budgets to see suggested limits based on your spending.")
        for b in st["budgets"]:
            facts.append(f"{b['name']}: {fmt(b['spent_minor'])} of {fmt(b['available_minor'])} ({b['status'].replace('_', ' ')}).")
            if b["status"] in ("at_risk", "warning"):
                estimates.append(f"{b['name']} is on pace for {fmt(b['projected_minor'])} by {b['period_end']}.")
    elif re.search(r"\bsubscription|recurring|netflix|spotify\b", q):
        tool = "subscriptions"
        ov = subscriptions.overview(db, user)
        data = {"monthly_total_minor": ov["monthly_total_minor"], "count": len(ov["subscriptions"])}
        facts.append(f"You track {len(ov['subscriptions'])} subscriptions costing about {fmt(ov['monthly_total_minor'])} a month.")
        found = [d for d in subscriptions.detect(db, user) if not d["tracked"]]
        if found:
            suggestions.append(f"I spotted {len(found)} repeating charges you aren't tracking yet: " + ", ".join(d["name"] for d in found[:3]) + ".")
    elif re.search(r"\b(forecast|month end|end of (the )?month|will i (run out|have)|predict|next month)\b", q):
        tool = "forecast"
        me = forecast.month_end(db, user)
        data = me
        facts.append(f"Spent so far this month: {fmt(me['spent_so_far_minor'])}.")
        estimates.append(f"Projected month-end spending: {fmt(me['projected_spend_minor'])}; liquid balance about {fmt(me['projected_end_balance_minor'])}.")
        if me["shortage_date"]:
            estimates.append(f"Cash may run short around {me['shortage_date']}.")
    elif re.search(r"\bhealth|score\b", q):
        tool = "health"
        h = health.compute(db, user)
        data = {"score": h.get("score"), "components": [{k: c[k] for k in ("label", "score", "detail")} for c in h["components"]]}
        if h["status"] != "ok":
            facts.append(h["message"])
        else:
            facts.append(f"Your financial health score is {h['score']}/100 ({h['band'].replace('_', ' ')}).")
            facts.extend(c["detail"] for c in h["components"] if c["available"])
            suggestions.extend(f["tip"] for f in h["focus"])
    elif re.search(r"\b(debt|loan|emi|credit card)\b", q):
        tool = "debts"
        ov = debts.overview(db, user)
        keys = ("name", "balance_minor", "annual_rate_pct", "payoff_month")
        data = {"total_minor": ov["total_minor"], "debts": [{k: d[k] for k in keys} for d in ov["debts"]]}
        facts.append(f"Total tracked debt: {fmt(ov['total_minor'])} across {len(ov['debts'])} accounts.")
        if ov["avalanche"] and ov["avalanche"]["feasible"]:
            estimates.append(f"Paying minimums with the avalanche order, you'd be debt-free around {ov['avalanche']['debt_free_month']}.")
    elif re.search(r"\b(goal|saving for|save for)\b", q):
        tool = "goals"
        gl = goals.list_goals(db, user)["goals"]
        data = {"goals": [{k: g[k] for k in ("name", "saved_minor", "target_minor", "status")} for g in gl]}
        if not gl:
            facts.append("You haven't set any goals yet.")
        for g in gl:
            facts.append(f"{g['name']}: {fmt(g['saved_minor'])} of {fmt(g['target_minor'])} ({g['status'].replace('_', ' ')}).")
    elif re.search(r"\b(saving|savings rate|save)\b", q):
        tool = "savings"
        label, s, e = _period(q)
        fl = txview.load(db, uid, s.isoformat(), e.isoformat())
        data = {"income_minor": fl.earn, "spend_minor": fl.spend}
        if fl.earn:
            facts.append(f"In {label} you earned {fmt(fl.earn)} and spent {fmt(fl.spend)}: a savings rate of {(fl.earn - fl.spend) / fl.earn * 100:.0f}%.")
        else:
            facts.append(f"No income recorded for {label}.")
    elif re.search(r"\b(income|earn|earned|salary)\b", q):
        tool = "income"
        label, s, e = _period(q)
        fl = txview.load(db, uid, s.isoformat(), e.isoformat())
        data = {"income_minor": fl.earn}
        facts.append(f"Income in {label}: {fmt(fl.earn)}.")
    elif re.search(r"\b(spend|spent|spending|expense|kharch|cost|top categor|biggest|where did)\b", q):
        tool = "spending"
        label, s, e = _period(q)
        fl = txview.load(db, uid, s.isoformat(), e.isoformat())
        target = None
        for c in sorted(fl.categories.values(), key=lambda c: -len(c["name"])):
            names = [c["name"].lower()] + [k.lower() for k in c.get("keywords", []) if len(k) > 3]
            if any(re.search(rf"\b{re.escape(n)}\b", q) for n in names):
                target = c
                break
        if target:
            ids = {target["_id"]} | {cid for cid, c in fl.categories.items() if c.get("parent_id") == target["_id"]}
            total = sum(r["spend"] for r in fl.spend_rows() if r["category_id"] in ids)
            n = sum(1 for r in fl.spend_rows() if r["category_id"] in ids)
            data = {"category": target["name"], "spend_minor": total, "count": n}
            facts.append(f"You spent {fmt(total)} on {target['name']} in {label} ({n} transactions).")
        else:
            m = re.search(r"\b(?:at|on|from)\s+([a-z0-9][\w&' ]{2,30})", q)
            rows = []
            if m:
                key = m.group(1).strip()
                rows = [r for r in fl.spend_rows() if key in (r["merchant"] or "").lower() or key in r["description"].lower()]
            if rows:
                total = sum(r["spend"] for r in rows)
                data = {"match": m.group(1), "spend_minor": total, "count": len(rows)}
                facts.append(f"You spent {fmt(total)} matching “{m.group(1)}” in {label} ({len(rows)} transactions).")
            else:
                cats: dict[str, int] = {}
                for r in fl.spend_rows():
                    nm = fl.category_name(fl.top_category(r["category_id"]))
                    cats[nm] = cats.get(nm, 0) + r["spend"]
                top = sorted(cats.items(), key=lambda kv: -kv[1])[:5]
                data = {"spend_minor": fl.spend, "top": top}
                facts.append(f"Total spending in {label}: {fmt(fl.spend)}.")
                if top:
                    facts.append("Top categories: " + ", ".join(f"{k} {fmt(v)}" for k, v in top) + ".")
        if fl.unconverted:
            facts.append(f"{fl.unconverted} foreign-currency transactions without an exchange rate aren't included.")
    else:
        facts.append("I can answer questions about your spending, income, balances, budgets, subscriptions, debts, goals, "
                     "forecasts and health score, or check whether you can afford something.")
        suggestions.extend(["Try “How much did I spend on food this month?”", "Try “Can I afford 25k for a phone?”",
                            "Try “Will I run out of money this month?”"])

    from app.services import memory

    memories = [m["text"] for m in memory.list_memories(db, uid) if m["pinned"]][:10]
    text = " ".join(facts + estimates)
    provider = "local"
    if preferences(user).get("ai_external_processing_consent") and tool != "help":
        from app.services import llm

        phrased, provider = llm.phrase(question, {"facts": facts, "estimates": estimates, "suggestions": suggestions,
                                                  "currency": cur, "user_notes": memories})
        if phrased:
            text = phrased
    result = {"question": question, "answer": text, "facts": facts, "estimates": estimates, "suggestions": suggestions,
              "tool": tool, "provider": provider, "data": data,
              "disclaimer": "General information from your own records, not financial advice."}
    db.copilot_history.insert_one({"_id": new_id(), "user_id": uid, "question": question[:500], "tool": tool, "provider": provider,
                                   "created_at": utcnow()})
    return result
