"""Analytics engine: a registry of chart definitions computed from the user's ledger.

Every chart returns ``{"id", "title", "type", "data", "meta"}`` where amounts are
base-currency minor units. Charts only use the user's own data; an empty ledger
gives empty series (the UI shows an empty state), never placeholder numbers.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.services import txview
from app.services.users import base_currency, preferences

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass
class Ctx:
    db: Database
    user: dict[str, Any]
    start: date
    end: date
    prev_start: date
    prev_end: date
    flows: txview.Flows
    prev: txview.Flows
    wallet_id: str | None

    @property
    def uid(self) -> str:
        return self.user["_id"]


ChartFn = Callable[[Ctx], Any]
REGISTRY: dict[str, tuple[str, str, str, ChartFn]] = {}


def chart(cid: str, title: str, kind: str):
    def deco(fn: ChartFn) -> ChartFn:
        REGISTRY[cid] = (title, kind, (fn.__doc__ or "").strip(), fn)
        return fn
    return deco


def _by_category(flows: txview.Flows, top_level: bool = True) -> dict[str | None, int]:
    out: dict[str | None, int] = defaultdict(int)
    for r in flows.spend_rows():
        key = flows.top_category(r["category_id"]) if top_level else r["category_id"]
        out[key] += r["spend"]
    return out


def _series_by_day(flows: txview.Flows, start: date, end: date, field: str) -> list[dict[str, Any]]:
    totals: dict[str, int] = defaultdict(int)
    for r in flows.rows:
        totals[r["date"]] += r[field]
    out, d = [], start
    while d <= end:
        out.append({"date": d.isoformat(), "value": totals.get(d.isoformat(), 0)})
        d += timedelta(days=1)
    return out


# --- Charts -------------------------------------------------------------------------------

@chart("spending_by_category", "Spending by category", "donut")
def spending_by_category(c: Ctx) -> Any:
    """Share of spending per top-level category for the period."""
    data = [{"category_id": k, "name": c.flows.category_name(k), "value": v} for k, v in _by_category(c.flows).items() if v > 0]
    return sorted(data, key=lambda x: -x["value"])


@chart("subcategory_treemap", "Category breakdown", "treemap")
def subcategory_treemap(c: Ctx) -> Any:
    """Spending nested by category and subcategory."""
    tree: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in c.flows.spend_rows():
        parent = c.flows.top_category(r["category_id"])
        tree[c.flows.category_name(parent)][c.flows.category_name(r["category_id"])] += r["spend"]
    return [{"name": p, "children": [{"name": k, "value": v} for k, v in kids.items() if v > 0]} for p, kids in tree.items()]


@chart("income_vs_expense", "Income vs expenses", "bar")
def income_vs_expense(c: Ctx) -> Any:
    """Monthly income and spending across the period (minimum six months)."""
    start = min(c.start, txview.add_months(c.end.replace(day=1), -5))
    flows = c.flows if start >= c.start else txview.load(c.db, c.uid, start.isoformat(), c.end.isoformat(), wallet_id=c.wallet_id)
    months = {m: {"month": m, "income": 0, "expense": 0} for m in txview.months_between(start, c.end)}
    for r in flows.rows:
        m = months.get(r["date"][:7])
        if m:
            m["income"] += r["earn"]
            m["expense"] += r["spend"]
    for m in months.values():
        m["net"] = m["income"] - m["expense"]
    return list(months.values())


@chart("daily_spending", "Daily spending", "line")
def daily_spending(c: Ctx) -> Any:
    """Spending per day with a 7-day moving average."""
    series = _series_by_day(c.flows, c.start, min(c.end, date.today()), "spend")
    for i, p in enumerate(series):
        window = series[max(0, i - 6): i + 1]
        p["avg7"] = round(sum(x["value"] for x in window) / len(window))
    return series


@chart("cumulative_spending", "Cumulative spending vs last period", "area")
def cumulative_spending(c: Ctx) -> Any:
    """Running total this period against the same day of the previous period."""
    cur = _series_by_day(c.flows, c.start, c.end, "spend")
    prev = _series_by_day(c.prev, c.prev_start, c.prev_end, "spend")
    out, a, b, today = [], 0, 0, date.today().isoformat()
    for i in range(max(len(cur), len(prev))):
        if i < len(cur):
            a += cur[i]["value"]
        if i < len(prev):
            b += prev[i]["value"]
        day_cur = cur[i]["date"] if i < len(cur) else None
        out.append({"day": i + 1, "current": a if day_cur and day_cur <= today else None, "previous": b if i < len(prev) else None})
    return out


@chart("category_trend", "Category trend", "stacked-area")
def category_trend(c: Ctx) -> Any:
    """Monthly spending for the five largest categories over the last 12 months."""
    start = txview.add_months(c.end.replace(day=1), -11)
    flows = txview.load(c.db, c.uid, start.isoformat(), c.end.isoformat(), wallet_id=c.wallet_id)
    totals = _by_category(flows)
    top = [k for k, _ in sorted(totals.items(), key=lambda kv: -kv[1])[:5]]
    months = {m: {"month": m, **{flows.category_name(k): 0 for k in top}, "Other": 0} for m in txview.months_between(start, c.end)}
    for r in flows.spend_rows():
        key = flows.top_category(r["category_id"])
        name = flows.category_name(key) if key in top else "Other"
        if r["date"][:7] in months:
            months[r["date"][:7]][name] += r["spend"]
    return {"series": [flows.category_name(k) for k in top] + ["Other"], "rows": list(months.values())}


@chart("weekday_hour_heatmap", "When you spend", "heatmap")
def weekday_hour_heatmap(c: Ctx) -> Any:
    """Spending by weekday and hour (transactions without a time are counted under 'any time')."""
    grid: dict[tuple[int, str], int] = defaultdict(int)
    for r in c.flows.spend_rows():
        wd = date.fromisoformat(r["date"]).weekday()
        hour = r["time"][:2] if r["time"] else "any"
        grid[(wd, hour)] += r["spend"]
    return [{"weekday": WEEKDAYS[wd], "hour": h, "value": v} for (wd, h), v in sorted(grid.items())]


@chart("calendar_heatmap", "Spending calendar", "calendar")
def calendar_heatmap(c: Ctx) -> Any:
    """Daily spending over the last 365 days."""
    start = date.today() - timedelta(days=364)
    flows = txview.load(c.db, c.uid, start.isoformat(), date.today().isoformat(), wallet_id=c.wallet_id)
    return [p for p in _series_by_day(flows, start, date.today(), "spend")]


@chart("top_merchants", "Top merchants", "bar-horizontal")
def top_merchants(c: Ctx) -> Any:
    """Merchants you spent the most with this period."""
    agg: dict[str, dict[str, Any]] = {}
    for r in c.flows.spend_rows():
        key = r["merchant_key"] or (r["description"] or "Unknown").lower()
        a = agg.setdefault(key, {"name": r["merchant"] or r["description"] or "Unknown", "value": 0, "count": 0})
        a["value"] += r["spend"]
        a["count"] += 1
    return sorted(agg.values(), key=lambda x: -x["value"])[:10]


@chart("payment_methods", "Payment methods", "donut")
def payment_methods(c: Ctx) -> Any:
    """How you paid this period."""
    agg: dict[str, int] = defaultdict(int)
    for r in c.flows.spend_rows():
        agg[r["payment_method"] or "unspecified"] += r["spend"]
    return [{"name": k, "value": v} for k, v in sorted(agg.items(), key=lambda kv: -kv[1]) if v > 0]


@chart("wallet_balances", "Wallet balances", "bar")
def wallet_balances(c: Ctx) -> Any:
    """Current balance of each wallet in base currency."""
    from app.services.ledger import balances_in_base

    data = balances_in_base(c.db, c.user)
    return [{"name": w["name"], "value": w["base_balance_minor"], "kind": w["kind"], "estimated": w["estimated"]}
            for w in data["wallets"]]


@chart("net_worth_trend", "Net worth", "area")
def net_worth_trend(c: Ctx) -> Any:
    """Net worth at each month end for the last 12 months (estimated where currencies were converted)."""
    from app.services.fx import convert
    from app.services.ledger import wallet_balances as wb

    out = []
    wallets = {w["_id"]: w for w in c.db.wallets.find({"user_id": c.uid, "include_in_net_worth": {"$ne": False}})}
    base = base_currency(c.user)
    end_month = date.today().replace(day=1)
    for i in range(11, -1, -1):
        m = txview.add_months(end_month, -i)
        as_of = min(txview.month_bounds(m)[1], date.today()).isoformat()
        bal = wb(c.db, c.uid, as_of)
        total = 0
        for wid, v in bal.items():
            if wid in wallets:
                conv = convert(c.db, c.uid, v, wallets[wid]["currency"], base, as_of)
                total += conv or 0
        out.append({"month": m.strftime("%Y-%m"), "value": total})
    return out


@chart("savings_rate_trend", "Savings rate", "line")
def savings_rate_trend(c: Ctx) -> Any:
    """Share of income kept each month: (income − spending) ÷ income."""
    rows = income_vs_expense(c)
    return [{"month": r["month"], "rate": round(r["net"] / r["income"] * 100, 1) if r["income"] else None} for r in rows]


@chart("needs_wants_savings", "Needs, wants & savings", "donut")
def needs_wants_savings(c: Ctx) -> Any:
    """Spending split by category group compared with the 50/30/20 guideline."""
    groups: dict[str, int] = defaultdict(int)
    for r in c.flows.spend_rows():
        cat = c.flows.categories.get(r["category_id"] or "", {})
        groups[cat.get("group", "wants")] += r["spend"]
    income = c.flows.earn
    saved = max(income - c.flows.spend, 0)
    data = [{"name": "Needs", "value": groups["needs"], "target_pct": 50}, {"name": "Wants", "value": groups["wants"], "target_pct": 30},
            {"name": "Savings", "value": saved + groups["savings"], "target_pct": 20}]
    return {"income": income, "groups": data}


@chart("budget_vs_actual", "Budget vs actual", "bar")
def budget_vs_actual(c: Ctx) -> Any:
    """Each budget's limit against spending so far this month."""
    from app.services.budgets import budget_status

    return [{"name": b["name"], "limit": b["limit_minor"], "spent": b["spent_minor"], "status": b["status"]}
            for b in budget_status(c.db, c.user)["budgets"]]


@chart("transaction_size_distribution", "Transaction sizes", "histogram")
def transaction_size_distribution(c: Ctx) -> Any:
    """How many expenses fall into each size bucket."""
    values = sorted(r["spend"] for r in c.flows.spend_rows() if r["spend"] > 0)
    if not values:
        return []
    edges = [0]
    top = values[-1]
    step = 1
    while step * 10 < top:
        step *= 10
    for mult in (1, 2, 5, 10, 20, 50, 100):
        edge = step * mult // 100
        if edge > edges[-1]:
            edges.append(edge)
    edges.append(top + 1)
    out = []
    for lo, hi in zip(edges, edges[1:], strict=False):
        out.append({"from": lo, "to": hi, "count": sum(1 for v in values if lo <= v < hi)})
    return [b for b in out if b["count"]]


@chart("largest_transactions", "Largest expenses", "list")
def largest_transactions(c: Ctx) -> Any:
    """The ten largest expenses this period."""
    rows = sorted(c.flows.spend_rows(), key=lambda r: -r["spend"])[:10]
    return [{"id": r["id"], "date": r["date"], "name": r["merchant"] or r["description"], "value": r["spend"],
             "category": c.flows.category_name(r["category_id"])} for r in rows]


@chart("recurring_vs_oneoff", "Recurring vs one-off", "donut")
def recurring_vs_oneoff(c: Ctx) -> Any:
    """Spending on merchants you pay every month versus one-off purchases."""
    from app.services.subscriptions import detect_recurring_keys

    keys = detect_recurring_keys(c.db, c.uid)
    rec = sum(r["spend"] for r in c.flows.spend_rows() if r["merchant_key"] in keys)
    return [{"name": "Recurring", "value": rec}, {"name": "One-off", "value": c.flows.spend - rec}]


@chart("cash_flow_waterfall", "Cash flow", "waterfall")
def cash_flow_waterfall(c: Ctx) -> Any:
    """From income to what's left: income, then each spending category."""
    steps = [{"name": "Income", "value": c.flows.earn}]
    for item in spending_by_category(c)[:6]:
        steps.append({"name": item["name"], "value": -item["value"]})
    rest = c.flows.spend - sum(-s["value"] for s in steps[1:])
    if rest:
        steps.append({"name": "Other", "value": -rest})
    steps.append({"name": "Left over", "value": c.flows.earn - c.flows.spend, "total": True})
    return steps


@chart("income_sources", "Income sources", "donut")
def income_sources(c: Ctx) -> Any:
    """Where your income came from."""
    agg: dict[str, int] = defaultdict(int)
    for r in c.flows.earn_rows():
        agg[c.flows.category_name(r["category_id"])] += r["earn"]
    return [{"name": k, "value": v} for k, v in sorted(agg.items(), key=lambda kv: -kv[1])]


@chart("time_of_day", "Time of day", "bar")
def time_of_day(c: Ctx) -> Any:
    """Spending in morning, afternoon, evening and night (timed transactions only)."""
    slots = {"Morning (5–12)": 0, "Afternoon (12–17)": 0, "Evening (17–22)": 0, "Night (22–5)": 0}
    for r in c.flows.spend_rows():
        if not r["time"]:
            continue
        h = int(r["time"][:2])
        key = "Morning (5–12)" if 5 <= h < 12 else "Afternoon (12–17)" if h < 17 and h >= 12 else "Evening (17–22)" if 17 <= h < 22 else "Night (22–5)"
        slots[key] += r["spend"]
    return [{"name": k, "value": v} for k, v in slots.items()]


@chart("weekday_spending", "Weekday pattern", "bar")
def weekday_spending(c: Ctx) -> Any:
    """Average spending per weekday."""
    totals, days = defaultdict(int), Counter()
    d = c.start
    while d <= min(c.end, date.today()):
        days[d.weekday()] += 1
        d += timedelta(days=1)
    for r in c.flows.spend_rows():
        totals[date.fromisoformat(r["date"]).weekday()] += r["spend"]
    return [{"name": WEEKDAYS[i], "value": round(totals[i] / days[i]) if days[i] else 0} for i in range(7)]


@chart("day_of_month", "Day of month", "bar")
def day_of_month(c: Ctx) -> Any:
    """Spending by day of the month over the last six months (shows salary-week effects)."""
    start = txview.add_months(date.today().replace(day=1), -5)
    flows = txview.load(c.db, c.uid, start.isoformat(), date.today().isoformat(), wallet_id=c.wallet_id)
    agg = defaultdict(int)
    for r in flows.spend_rows():
        agg[int(r["date"][8:10])] += r["spend"]
    return [{"day": d, "value": agg[d]} for d in range(1, 32)]


@chart("tag_breakdown", "Tags", "bar-horizontal")
def tag_breakdown(c: Ctx) -> Any:
    """Spending per tag."""
    agg = defaultdict(int)
    for r in c.flows.spend_rows():
        for t in r["tags"]:
            agg[t] += r["spend"]
    return [{"name": k, "value": v} for k, v in sorted(agg.items(), key=lambda kv: -kv[1])[:15]]


@chart("mood_spending", "Mood & impulse", "bar")
def mood_spending(c: Ctx) -> Any:
    """Spending you tagged with a mood or as impulse. Only uses what you recorded yourself."""
    agg = defaultdict(int)
    impulse = 0
    for r in c.flows.spend_rows():
        if r["mood"]:
            agg[r["mood"]] += r["spend"]
        if r["impulse"]:
            impulse += r["spend"]
    return {"moods": [{"name": k, "value": v} for k, v in agg.items()], "impulse_minor": impulse, "total_minor": c.flows.spend}


@chart("average_transaction_trend", "Average expense size", "line")
def average_transaction_trend(c: Ctx) -> Any:
    """Mean and median expense per month over the last 12 months."""
    start = txview.add_months(date.today().replace(day=1), -11)
    flows = txview.load(c.db, c.uid, start.isoformat(), date.today().isoformat(), wallet_id=c.wallet_id)
    by_m: dict[str, list[int]] = defaultdict(list)
    for r in flows.spend_rows():
        if r["spend"] > 0:
            by_m[r["date"][:7]].append(r["spend"])
    return [{"month": m, "mean": round(statistics.fmean(by_m[m])) if by_m[m] else None,
             "median": round(statistics.median(by_m[m])) if by_m[m] else None} for m in txview.months_between(start, date.today())]


@chart("category_comparison", "This period vs last", "bar")
def category_comparison(c: Ctx) -> Any:
    """Category spending compared with the previous period."""
    cur, prev = _by_category(c.flows), _by_category(c.prev)
    out = []
    for k in set(cur) | set(prev):
        a, b = cur.get(k, 0), prev.get(k, 0)
        out.append({"name": c.flows.category_name(k), "current": a, "previous": b,
                    "change_pct": round((a - b) / b * 100, 1) if b else None})
    return sorted(out, key=lambda x: -(x["current"] + x["previous"]))


@chart("money_flow", "Money map", "sankey")
def money_flow(c: Ctx) -> Any:
    """Income sources → wallets → spending categories and savings."""
    from app.services.insights import money_map

    return money_map(c.db, c.user, c.start.isoformat(), c.end.isoformat())


@chart("spending_velocity", "Spending pace", "line")
def spending_velocity(c: Ctx) -> Any:
    """Cumulative spending against an even pace that would use this period's income."""
    days = (c.end - c.start).days + 1
    income = c.flows.earn or c.prev.earn
    cur, acc, out = _series_by_day(c.flows, c.start, c.end, "spend"), 0, []
    for i, p in enumerate(cur):
        acc += p["value"]
        out.append({"date": p["date"], "actual": acc if p["date"] <= date.today().isoformat() else None,
                    "even_pace": round(income * (i + 1) / days) if income else None})
    return out


@chart("source_breakdown", "How you logged", "donut")
def source_breakdown(c: Ctx) -> Any:
    """Transactions by entry method (manual, voice, receipt, import…)."""
    agg = Counter(r["source"] or "manual" for r in c.flows.rows)
    return [{"name": k, "value": v} for k, v in agg.most_common()]


@chart("debt_overview", "Debts", "bar")
def debt_overview(c: Ctx) -> Any:
    """Outstanding balance on each debt you track."""
    return [{"name": d["name"], "value": d["balance_minor"], "rate": d["annual_rate_pct"]}
            for d in c.db.debts.find({"user_id": c.uid, "closed": {"$ne": True}})]


# --- Public API ------------------------------------------------------------------------------

def catalog() -> list[dict[str, str]]:
    return [{"id": k, "title": v[0], "type": v[1], "description": v[2]} for k, v in REGISTRY.items()]


def build_ctx(db: Database, user: dict[str, Any], period: str = "month", start: str | None = None, end: str | None = None,
              wallet_id: str | None = None, category_id: str | None = None) -> Ctx:
    s, e, ps, pe = txview.resolve_period(period, start, end)
    cats = None
    if category_id:
        cats = [category_id] + [c["_id"] for c in db.categories.find({"user_id": user["_id"], "parent_id": category_id}, {"_id": 1})]
    flows = txview.load(db, user["_id"], s.isoformat(), e.isoformat(), wallet_id=wallet_id, category_ids=cats)
    prev = txview.load(db, user["_id"], ps.isoformat(), pe.isoformat(), wallet_id=wallet_id, category_ids=cats)
    return Ctx(db, user, s, e, ps, pe, flows, prev, wallet_id)


def compute(ctx: Ctx, chart_ids: list[str]) -> list[dict[str, Any]]:
    out = []
    for cid in chart_ids:
        if cid not in REGISTRY:
            raise AppError("unknown_chart", f"Unknown chart '{cid}'.", 404)
        title, kind, desc, fn = REGISTRY[cid]
        out.append({"id": cid, "title": title, "type": kind, "description": desc, "data": fn(ctx)})
    return out


def overview(ctx: Ctx) -> dict[str, Any]:
    cur_spend, prev_spend = ctx.flows.spend, ctx.prev.spend
    return {
        "currency": base_currency(ctx.user), "period": {"start": ctx.start.isoformat(), "end": ctx.end.isoformat()},
        "previous_period": {"start": ctx.prev_start.isoformat(), "end": ctx.prev_end.isoformat()},
        "income_minor": ctx.flows.earn, "expense_minor": cur_spend, "net_minor": ctx.flows.earn - cur_spend,
        "previous_income_minor": ctx.prev.earn, "previous_expense_minor": prev_spend,
        "expense_change_pct": round((cur_spend - prev_spend) / prev_spend * 100, 1) if prev_spend else None,
        "savings_rate_pct": round((ctx.flows.earn - cur_spend) / ctx.flows.earn * 100, 1) if ctx.flows.earn else None,
        "transaction_count": len(ctx.flows.rows), "unconverted_count": ctx.flows.unconverted,
        "emergency_fund_target_months": preferences(ctx.user)["emergency_fund_months"],
    }
