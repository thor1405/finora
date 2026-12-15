"""Insight engines built on the user's own ledger.

* money_map      – Sankey of income → wallets/pool → categories and savings
* time_machine   – your finances as of a past date, compared with today
* leaks          – small frequent spends, fees, duplicate charges, rising prices
* inflation      – personal price change for things you buy repeatedly
* behaviour      – patterns you can act on (weekend, payday, late-night, impulse
                   you tagged). No inferences about health or mental state.
* timeline       – milestones in your money history
* achievements   – progress badges computed from real activity
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.db.mongo import utcnow
from app.services import txview
from app.services.users import base_currency


def money_map(db: Database, user: dict[str, Any], start: str, end: str) -> dict[str, Any]:
    flows = txview.load(db, user["_id"], start, end)
    nodes: list[dict[str, Any]] = []
    index: dict[str, int] = {}

    def node(name: str, group: str) -> int:
        key = f"{group}:{name}"
        if key not in index:
            index[key] = len(nodes)
            nodes.append({"name": name, "group": group})
        return index[key]

    links: dict[tuple[int, int], int] = defaultdict(int)
    pool = node("Money in", "pool")
    for r in flows.earn_rows():
        links[(node(flows.category_name(r["category_id"]), "income"), pool)] += r["earn"]
    spent = defaultdict(int)
    for r in flows.spend_rows():
        spent[flows.category_name(flows.top_category(r["category_id"]))] += r["spend"]
    total_spend = 0
    for name, v in sorted(spent.items(), key=lambda kv: -kv[1]):
        if v > 0:
            links[(pool, node(name, "expense"))] += v
            total_spend += v
    saved = flows.earn - total_spend
    if saved > 0:
        links[(pool, node("Saved", "savings"))] += saved
    elif saved < 0:
        links[(node("From savings", "savings"), pool)] += -saved
    return {"nodes": nodes, "links": [{"source": s, "target": t, "value": v} for (s, t), v in links.items() if v > 0],
            "income_minor": flows.earn, "spend_minor": total_spend, "saved_minor": saved, "unconverted_count": flows.unconverted}


def time_machine(db: Database, user: dict[str, Any], on: str, cut_category_id: str | None = None, cut_pct: float = 0) -> dict[str, Any]:
    from app.services.ledger import balances_in_base

    then = date.fromisoformat(on)
    today = date.today()
    past = balances_in_base(db, user, on)
    now = balances_in_base(db, user)
    ms, me = txview.month_bounds(then)
    then_flows = txview.load(db, user["_id"], ms.isoformat(), me.isoformat())
    cms, _ = txview.month_bounds(today)
    now_flows = txview.load(db, user["_id"], cms.isoformat(), today.isoformat())
    counterfactual = None
    if cut_category_id and cut_pct > 0:
        since = txview.load(db, user["_id"], on, today.isoformat())
        ids = {cut_category_id} | {c for c, v in since.categories.items() if v.get("parent_id") == cut_category_id}
        total = sum(r["spend"] for r in since.spend_rows() if r["category_id"] in ids)
        counterfactual = {"category": since.category_name(cut_category_id), "cut_pct": cut_pct, "spent_since_minor": total,
                          "would_have_saved_minor": round(total * cut_pct / 100)}
    top_then = Counter()
    for r in then_flows.spend_rows():
        top_then[then_flows.category_name(then_flows.top_category(r["category_id"]))] += r["spend"]
    return {"date": on, "net_worth_then_minor": past["total_minor"], "net_worth_now_minor": now["total_minor"],
            "change_minor": now["total_minor"] - past["total_minor"],
            "month_then": {"month": ms.strftime("%Y-%m"), "income_minor": then_flows.earn, "spend_minor": then_flows.spend,
                           "top_categories": [{"name": k, "value": v} for k, v in top_then.most_common(5)]},
            "month_now": {"month": cms.strftime("%Y-%m"), "income_minor": now_flows.earn, "spend_minor": now_flows.spend},
            "wallets_then": past["wallets"], "counterfactual": counterfactual, "estimated": past["estimated"] or now["estimated"]}


def leaks(db: Database, user: dict[str, Any], days: int = 90) -> dict[str, Any]:
    uid = user["_id"]
    start = (date.today() - timedelta(days=days)).isoformat()
    flows = txview.load(db, uid, start, date.today().isoformat(), kinds=("expense",))
    rows = flows.spend_rows()
    findings: list[dict[str, Any]] = []
    if not rows:
        return {"findings": [], "period_days": days, "monthly_leak_minor": 0}
    values = sorted(r["spend"] for r in rows)
    small_cut = values[len(values) // 3]
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r["spend"] <= small_cut:
            groups[r["merchant_key"] or flows.category_name(r["category_id"])].append(r)
    months = days / 30
    for key, rs in groups.items():
        if len(rs) >= 6:
            total = sum(r["spend"] for r in rs)
            findings.append({"type": "small_frequent", "title": f"Frequent small spends: {rs[-1]['merchant'] or key}",
                             "detail": f"{len(rs)} purchases in {days} days, averaging {round(total / len(rs))} each.",
                             "monthly_minor": round(total / months), "yearly_minor": round(total / months * 12), "count": len(rs)})
    fee_ids = {cid for cid, c in flows.categories.items() if c["name"] in ("Fees & Charges",)}
    fee_words = ("late fee", "convenience fee", "penalty", "overdraft", "annual fee")
    fees = [r for r in rows if r["category_id"] in fee_ids or any(w in r["description"].lower() for w in fee_words)]
    if fees:
        total = sum(r["spend"] for r in fees)
        findings.append({"type": "fees", "title": "Fees and charges", "detail": f"{len(fees)} fees or penalties in {days} days.",
                         "monthly_minor": round(total / months), "yearly_minor": round(total / months * 12), "count": len(fees)})
    seen: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        k = (r["date"], r["merchant_key"] or r["description"].lower(), r["spend"])
        if k in seen:
            findings.append({"type": "possible_duplicate", "title": f"Possible double charge: {r['merchant'] or r['description']}",
                             "detail": f"Two identical charges on {r['date']}.", "monthly_minor": 0, "yearly_minor": 0,
                             "transaction_ids": [seen[k]["id"], r["id"]]})
        else:
            seen[k] = r
    for s in db.subscriptions.find({"user_id": uid, "status": "active"}):
        hist = s.get("price_history") or []
        if len(hist) >= 2 and hist[-1]["amount_minor"] > hist[-2]["amount_minor"]:
            findings.append({"type": "price_increase", "title": f"{s['name']} got more expensive",
                             "detail": f"Price went up on {hist[-1]['date']}.", "monthly_minor": hist[-1]["amount_minor"] - hist[-2]["amount_minor"],
                             "yearly_minor": (hist[-1]["amount_minor"] - hist[-2]["amount_minor"]) * 12})
        if s.get("usage") in ("rarely", "never"):
            findings.append({"type": "unused_subscription", "title": f"Rarely used: {s['name']}", "detail": "You marked this as rarely used.",
                             "monthly_minor": s["amount_minor"] if s["cadence"] == "monthly" else round(s["amount_minor"] / 12),
                             "yearly_minor": s["amount_minor"] * {"weekly": 52, "monthly": 12, "quarterly": 4, "yearly": 1}[s["cadence"]]})
    findings.sort(key=lambda f: -f.get("yearly_minor", 0))
    return {"findings": findings, "period_days": days, "currency": base_currency(user),
            "monthly_leak_minor": sum(f["monthly_minor"] for f in findings if f["type"] in ("small_frequent", "fees", "unused_subscription"))}


def inflation(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    """Personal inflation: change in what you pay for repeat purchases (same merchant, or same receipt item)."""
    uid = user["_id"]
    today = date.today()
    recent_start = txview.add_months(today.replace(day=1), -3)
    year_ago_start = txview.add_months(recent_start, -12)
    year_ago_end = txview.add_months(today.replace(day=1), -12) - timedelta(days=1)
    recent = txview.load(db, uid, recent_start.isoformat(), today.isoformat(), kinds=("expense",))
    older = txview.load(db, uid, year_ago_start.isoformat(), year_ago_end.isoformat(), kinds=("expense",))
    basis = "year_over_year"
    if not older.rows:
        mid = txview.add_months(today.replace(day=1), -6)
        older = txview.load(db, uid, txview.add_months(mid, -6).isoformat(), (mid - timedelta(days=1)).isoformat(), kinds=("expense",))
        recent = txview.load(db, uid, mid.isoformat(), today.isoformat(), kinds=("expense",))
        basis = "last_6_vs_previous_6_months"

    def unit_prices(flows: txview.Flows) -> dict[str, list[float]]:
        out: dict[str, list[float]] = defaultdict(list)
        for r in flows.rows:
            for it in r["items"]:
                if it.get("amount_minor") and it.get("quantity"):
                    out[f"item:{it['name'].lower()[:40]}"].append(it["amount_minor"] / it["quantity"])
            if r["merchant_key"]:
                out[f"merchant:{r['merchant_key']}"].append(r["base"])
        return out

    a, b = unit_prices(older), unit_prices(recent)
    rows, weights = [], 0.0
    weighted = 0.0
    for key in set(a) & set(b):
        if len(a[key]) < 2 or len(b[key]) < 2:
            continue
        old, new = statistics.median(a[key]), statistics.median(b[key])
        if old <= 0:
            continue
        change = (new - old) / old
        w = sum(b[key])
        weighted += change * w
        weights += w
        rows.append({"key": key.split(":", 1)[1], "type": key.split(":", 1)[0], "old_median_minor": round(old),
                     "new_median_minor": round(new), "change_pct": round(change * 100, 1)})
    rows.sort(key=lambda r: -abs(r["change_pct"]))
    return {"personal_inflation_pct": round(weighted / weights * 100, 1) if weights else None, "basis": basis,
            "items": rows[:30], "tracked": len(rows),
            "note": "Based on the typical amount you paid at the same merchants (or for the same receipt items). "
                    "Changes in what you buy also affect this, so treat it as an estimate."}


def behaviour(db: Database, user: dict[str, Any], days: int = 180) -> dict[str, Any]:
    uid = user["_id"]
    start = date.today() - timedelta(days=days)
    flows = txview.load(db, uid, start.isoformat(), date.today().isoformat())
    spend = flows.spend_rows()
    patterns: list[dict[str, Any]] = []
    if len(spend) < 15:
        return {"patterns": [], "message": "Log a few more weeks of spending to see patterns.", "period_days": days}
    wkend = [r for r in spend if date.fromisoformat(r["date"]).weekday() >= 5]
    day_count = Counter(date.fromisoformat((start + timedelta(days=i)).isoformat()).weekday() >= 5 for i in range(days))
    if day_count[True] and day_count[False]:
        we = sum(r["spend"] for r in wkend) / day_count[True]
        wd = sum(r["spend"] for r in spend if r not in wkend) / day_count[False]
        if wd and we / wd > 1.4:
            patterns.append({"key": "weekend", "title": "Weekends cost more", "detail": f"You spend about {we / wd:.1f}× more per day on weekends.",
                             "suggestion": "Plan a weekend budget on Friday."})
    incomes = sorted({r["date"] for r in flows.earn_rows() if r["earn"] >= max(flows.earn / max(len(flows.earn_rows()), 1), 1)})
    if incomes:
        after = sum(r["spend"] for r in spend if any(0 <= (date.fromisoformat(r["date"]) - date.fromisoformat(d)).days < 7 for d in incomes))
        share = after / max(flows.spend, 1)
        expected = min(len(incomes) * 7 / days, 1)
        if share > expected * 1.5 and share > 0.3:
            patterns.append({"key": "payday", "title": "Spending jumps after payday",
                             "detail": f"{share * 100:.0f}% of spending happens in the week after income arrives.",
                             "suggestion": "Move savings out on payday before spending starts."})
    late = [r for r in spend if r["time"] and (int(r["time"][:2]) >= 22 or int(r["time"][:2]) < 5)]
    timed = [r for r in spend if r["time"]]
    if timed and len(late) / len(timed) > 0.15:
        patterns.append({"key": "late_night", "title": "Late-night purchases",
                         "detail": f"{len(late) / len(timed) * 100:.0f}% of timed purchases happen between 10 pm and 5 am.",
                         "suggestion": "Try keeping items in your cart overnight before paying."})
    imp = [r for r in spend if r["impulse"]]
    if imp:
        patterns.append({"key": "impulse", "title": "Purchases you marked as impulse",
                         "detail": f"{len(imp)} purchases ({sum(r['spend'] for r in imp) / max(flows.spend, 1) * 100:.0f}% of spending).",
                         "suggestion": "Use the wishlist cooling-off period for non-essentials."})
    moods = defaultdict(list)
    for r in spend:
        if r["mood"]:
            moods[r["mood"]].append(r["spend"])
    if len(moods) >= 2:
        avg = {m: statistics.fmean(v) for m, v in moods.items() if len(v) >= 3}
        if len(avg) >= 2:
            hi = max(avg, key=avg.get)
            patterns.append({"key": "mood", "title": f"Bigger purchases when you tagged “{hi}”",
                             "detail": "Based only on moods you recorded yourself.", "suggestion": "Notice the pattern; no judgement."})
    days_with_spend = {r["date"] for r in spend}
    no_spend = sum(1 for i in range(days) if (start + timedelta(days=i)).isoformat() not in days_with_spend)
    return {"patterns": patterns, "no_spend_days": no_spend, "period_days": days,
            "note": "Patterns describe spending only. FINORA doesn't infer anything about your health or wellbeing."}


def timeline(db: Database, user: dict[str, Any]) -> list[dict[str, Any]]:
    uid = user["_id"]
    events: list[dict[str, Any]] = []
    first = db.transactions.find_one({"user_id": uid}, sort=[("date", 1)])
    if first:
        events.append({"date": first["date"], "type": "start", "title": "Started tracking with FINORA"})
    for t in db.transactions.find({"user_id": uid, "kind": "expense"}).sort("amount_minor", -1).limit(3):
        events.append({"date": t["date"], "type": "big_purchase", "title": f"Big purchase: {t.get('merchant') or t.get('description')}",
                       "amount_minor": t["amount_minor"]})
    labels_flows = txview.load(db, uid, None, None, kinds=("income",))
    by_month: dict[str, int] = defaultdict(int)
    for r in labels_flows.rows:
        by_month[r["date"][:7]] += r["earn"]
    months = sorted(by_month)
    for a, b in zip(months, months[1:], strict=False):
        if by_month[a] and by_month[b] >= by_month[a] * 1.15 and by_month[b] - by_month[a] > 0:
            events.append({"date": b + "-01", "type": "income_up", "title": "Income went up",
                           "amount_minor": by_month[b] - by_month[a]})
    for g in db.goals.find({"user_id": uid, "completed_at": {"$ne": None}}):
        events.append({"date": g["completed_at"].date().isoformat(), "type": "goal", "title": f"Goal reached: {g['name']}"})
    for d in db.debts.find({"user_id": uid, "closed": True}):
        last = db.debt_payments.find_one({"user_id": uid, "debt_id": d["_id"]}, sort=[("date", -1)])
        if last:
            events.append({"date": last["date"], "type": "debt_free", "title": f"Paid off {d['name']}"})
    for s in db.subscriptions.find({"user_id": uid}):
        events.append({"date": s["created_at"].date().isoformat(), "type": "subscription", "title": f"Tracking subscription: {s['name']}"})
    for a in db.achievements.find({"user_id": uid}):
        events.append({"date": a["unlocked_at"].date().isoformat(), "type": "achievement", "title": f"Achievement: {a['title']}"})
    return sorted(events, key=lambda e: e["date"], reverse=True)


ACHIEVEMENTS = [
    ("first_log", "First entry", "Logged your first transaction.", 10),
    ("streak_7", "Week streak", "Logged spending 7 days in a row.", 25),
    ("streak_30", "Month streak", "Logged spending 30 days in a row.", 75),
    ("first_budget", "Planner", "Created your first budget.", 15),
    ("budget_month", "On budget", "Finished a month with every budget on track.", 50),
    ("goal_set", "Dreamer", "Set a savings goal.", 10),
    ("goal_done", "Goal getter", "Completed a savings goal.", 100),
    ("ef_1", "Safety net", "Emergency fund covers 1 month of spending.", 40),
    ("ef_3", "Cushion", "Emergency fund covers 3 months.", 80),
    ("ef_6", "Fortress", "Emergency fund covers 6 months.", 150),
    ("saver_20", "Super saver", "Saved 20% or more of income in a month.", 60),
    ("debt_free", "Debt slayer", "Paid off a debt.", 120),
    ("voice_log", "Talker", "Logged a transaction by voice.", 10),
    ("receipt_log", "Paper trail", "Saved a transaction from a receipt.", 10),
    ("no_spend", "Zero day", "Had a no-spend day after logging for two weeks.", 15),
]


def _streak(dates: set[str]) -> int:
    best = cur = 0
    prev = None
    for d in sorted(dates):
        dd = date.fromisoformat(d)
        cur = cur + 1 if prev and (dd - prev).days == 1 else 1
        best = max(best, cur)
        prev = dd
    return best


def achievements(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    from app.services import forecast

    uid = user["_id"]
    earned: dict[str, bool] = {}
    count = db.transactions.count_documents({"user_id": uid})
    earned["first_log"] = count > 0
    log_dates = {t["date"] for t in db.transactions.find({"user_id": uid}, {"date": 1})}
    streak = _streak(log_dates)
    earned["streak_7"], earned["streak_30"] = streak >= 7, streak >= 30
    earned["first_budget"] = db.budgets.count_documents({"user_id": uid}, limit=1) > 0
    earned["goal_set"] = db.goals.count_documents({"user_id": uid}, limit=1) > 0
    earned["goal_done"] = db.goals.count_documents({"user_id": uid, "completed_at": {"$ne": None}}, limit=1) > 0
    earned["debt_free"] = db.debts.count_documents({"user_id": uid, "closed": True}, limit=1) > 0
    earned["voice_log"] = db.transactions.count_documents({"user_id": uid, "source": "voice"}, limit=1) > 0
    earned["receipt_log"] = db.transactions.count_documents({"user_id": uid, "source": "receipt"}, limit=1) > 0
    labels, spend, earn = forecast.monthly_series(db, uid, 12)
    earned["saver_20"] = any(e and (e - s) / e >= 0.2 for s, e in zip(spend, earn, strict=True))
    avg = statistics.fmean(spend[-3:]) if spend else 0
    liquid = forecast._liquid_balance(db, user)[0] if avg else 0  # noqa: SLF001
    for k, m in (("ef_1", 1), ("ef_3", 3), ("ef_6", 6)):
        earned[k] = bool(avg) and liquid >= avg * m
    spend_dates = {t["date"] for t in db.transactions.find({"user_id": uid, "kind": "expense"}, {"date": 1})}
    first = min(spend_dates) if spend_dates else None
    earned["no_spend"] = bool(first) and any(
        (date.fromisoformat(first) + timedelta(days=i)).isoformat() not in spend_dates
        for i in range(14, max((date.today() - date.fromisoformat(first)).days, 14)))
    earned["budget_month"] = False
    if earned["first_budget"]:
        from app.services import budgets

        last_month_day = date.today().replace(day=1) - timedelta(days=1)
        status = budgets.budget_status(db, user, last_month_day)["budgets"]
        earned["budget_month"] = bool(status) and all(b["status"] != "over" for b in status)
    unlocked = {a["key"]: a for a in db.achievements.find({"user_id": uid})}
    now = utcnow()
    for key, title, _desc, pts in ACHIEVEMENTS:
        if earned.get(key) and key not in unlocked:
            doc = {"_id": f"{uid}:{key}", "user_id": uid, "key": key, "title": title, "points": pts, "unlocked_at": now}
            db.achievements.update_one({"_id": doc["_id"]}, {"$setOnInsert": doc}, upsert=True)
            unlocked[key] = doc
    items = [{"key": k, "title": t, "description": d, "points": p, "unlocked": k in unlocked,
              "unlocked_at": unlocked[k]["unlocked_at"] if k in unlocked else None} for k, t, d, p in ACHIEVEMENTS]
    points = sum(i["points"] for i in items if i["unlocked"])
    level = 1 + points // 100
    return {"items": items, "points": points, "level": level, "next_level_at": level * 100, "logging_streak_days": streak}
