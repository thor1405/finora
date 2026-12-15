"""Read-side view of the ledger used by analytics, forecasting and insights.

Every flow is expressed in the user's base currency. Converted values were
fixed at posting time (rate stored on the posting). Transactions whose currency
could not be converted are counted in ``unconverted`` and left out of totals,
never guessed.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database


@dataclass
class Flows:
    rows: list[dict[str, Any]]
    unconverted: int = 0
    categories: dict[str, dict[str, Any]] = field(default_factory=dict)

    def spend_rows(self) -> list[dict[str, Any]]:
        return [r for r in self.rows if r["spend"] != 0]

    def earn_rows(self) -> list[dict[str, Any]]:
        return [r for r in self.rows if r["earn"] != 0]

    @property
    def spend(self) -> int:
        return sum(r["spend"] for r in self.rows)

    @property
    def earn(self) -> int:
        return sum(r["earn"] for r in self.rows)

    def category_name(self, cid: str | None) -> str:
        if not cid:
            return "Uncategorised"
        return self.categories.get(cid, {}).get("name", "Uncategorised")

    def top_category(self, cid: str | None) -> str | None:
        """Parent category id when the category is a subcategory."""
        if not cid:
            return None
        cat = self.categories.get(cid)
        return cat.get("parent_id") or cid if cat else cid


def base_value(t: dict[str, Any]) -> int | None:
    postings = t.get("postings") or []
    if not postings:
        return None
    first = postings[0]
    if first.get("base_amount_minor") is None:
        return None
    return abs(int(first["base_amount_minor"]))


def load(db: Database, user_id: str, start: str | None, end: str | None, *, wallet_id: str | None = None,
         category_ids: list[str] | None = None, kinds: tuple[str, ...] | None = None, include_transfers: bool = False) -> Flows:
    f: dict[str, Any] = {"user_id": user_id}
    if start or end:
        f["date"] = {k: v for k, v in (("$gte", start), ("$lte", end)) if v}
    if wallet_id:
        f["postings.wallet_id"] = wallet_id
    if category_ids:
        f["category_id"] = {"$in": category_ids}
    if kinds:
        f["kind"] = {"$in": list(kinds)}
    elif not include_transfers:
        f["kind"] = {"$in": ["expense", "income", "refund"]}
    proj = {"notes": 0, "revisions": 0}
    cats = {c["_id"]: c for c in db.categories.find({"user_id": user_id})}
    rows, unconverted = [], 0
    for t in db.transactions.find(f, proj).sort([("date", 1), ("time", 1)]):
        val = base_value(t)
        if val is None:
            unconverted += 1
            continue
        spend = val if t["kind"] == "expense" else -val if t["kind"] == "refund" else 0
        earn = val if t["kind"] == "income" else 0
        rows.append({
            "id": t["_id"], "date": t["date"], "time": t.get("time"), "kind": t["kind"], "base": val, "spend": spend,
            "earn": earn, "category_id": t.get("category_id"), "merchant": t.get("merchant"),
            "merchant_key": t.get("merchant_key"), "description": t.get("description") or "", "wallet_id": t.get("wallet_id"),
            "payment_method": t.get("payment_method"), "tags": t.get("tags") or [], "impulse": t.get("impulse", False),
            "mood": t.get("mood"), "motivation": t.get("motivation"), "source": t.get("source"),
            "to_wallet_id": t.get("to_wallet_id"), "items": t.get("items") or [],
        })
    return Flows(rows=rows, unconverted=unconverted, categories=cats)


# --- Period helpers -----------------------------------------------------------------------

def month_bounds(d: date) -> tuple[date, date]:
    return d.replace(day=1), d.replace(day=calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def resolve_period(period: str = "month", start: str | None = None, end: str | None = None, today: date | None = None
                   ) -> tuple[date, date, date, date]:
    """Return (start, end, previous_start, previous_end) for a named or custom period."""
    today = today or date.today()
    if period == "custom" and start and end:
        s, e = date.fromisoformat(start), date.fromisoformat(end)
        if e < s:
            s, e = e, s
        span = (e - s).days + 1
        return s, e, s - timedelta(days=span), s - timedelta(days=1)
    if period == "week":
        s = today - timedelta(days=today.weekday())
        return s, s + timedelta(days=6), s - timedelta(days=7), s - timedelta(days=1)
    if period == "quarter":
        qm = (today.month - 1) // 3 * 3 + 1
        s = date(today.year, qm, 1)
        e = add_months(s, 3) - timedelta(days=1)
        ps = add_months(s, -3)
        return s, e, ps, s - timedelta(days=1)
    if period == "year":
        s = date(today.year, 1, 1)
        return s, date(today.year, 12, 31), date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if period == "last_30":
        return today - timedelta(days=29), today, today - timedelta(days=59), today - timedelta(days=30)
    if period == "last_12_months":
        s = add_months(today.replace(day=1), -11)
        return s, today, add_months(s, -12), s - timedelta(days=1)
    s, e = month_bounds(today)
    ps, pe = month_bounds(add_months(s, -1))
    return s, e, ps, pe


def months_between(s: date, e: date) -> list[str]:
    out, cur = [], s.replace(day=1)
    while cur <= e:
        out.append(cur.strftime("%Y-%m"))
        cur = add_months(cur, 1)
    return out
