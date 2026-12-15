"""Exchange rates with history.

A rate document means ``1 <base> = <rate> <quote>`` on ``date``. Lookups use
the most recent rate on or before the requested date: a user's own manual
rate wins over the global reference rate (ECB via Frankfurter, optional). The
inverse pair is used when only the opposite direction is stored. Converted
figures are always flagged as estimates; the rate used is stored with each
posting so historical values never silently change.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from pymongo import UpdateOne
from pymongo.database import Database

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.money import SUPPORTED_CURRENCIES, Money, get_currency
from app.db.mongo import new_id, utcnow

log = logging.getLogger("finora.fx")


def _lookup(db: Database, user_id: str | None, base: str, quote: str, day: str) -> Decimal | None:
    for owner in ([user_id] if user_id else []) + [None]:
        doc = db.exchange_rates.find_one(
            {"user_id": owner, "base": base, "quote": quote, "date": {"$lte": day}}, sort=[("date", -1)]
        )
        if doc:
            return Decimal(doc["rate"])
    return None


def rate_for(db: Database, user_id: str | None, from_ccy: str, to_ccy: str, day: str | None = None) -> Decimal | None:
    if from_ccy == to_ccy:
        return Decimal(1)
    day = day or date.today().isoformat()
    direct = _lookup(db, user_id, from_ccy, to_ccy, day)
    if direct is not None:
        return direct
    inverse = _lookup(db, user_id, to_ccy, from_ccy, day)
    if inverse is not None and inverse != 0:
        return (Decimal(1) / inverse).quantize(Decimal("0.0000000001"))
    return None


def convert(db: Database, user_id: str | None, amount_minor: int, from_ccy: str, to_ccy: str, day: str | None = None) -> int | None:
    rate = rate_for(db, user_id, from_ccy, to_ccy, day)
    if rate is None:
        return None
    return Money(amount_minor, from_ccy).convert(rate, to_ccy).minor


def set_rate(db: Database, user_id: str | None, base: str, quote: str, rate: str, day: str, source: str = "manual") -> dict[str, Any]:
    get_currency(base)
    get_currency(quote)
    try:
        value = Decimal(str(rate))
    except InvalidOperation as exc:
        raise AppError("invalid_rate", "Rate must be a number.", 422) from exc
    if value <= 0:
        raise AppError("invalid_rate", "Rate must be positive.", 422)
    doc = {"user_id": user_id, "base": base, "quote": quote, "date": day, "rate": str(value), "source": source,
           "updated_at": utcnow()}
    db.exchange_rates.update_one({"user_id": user_id, "base": base, "quote": quote, "date": day},
                                 {"$set": doc, "$setOnInsert": {"_id": new_id()}}, upsert=True)
    return doc


def list_rates(db: Database, user_id: str, limit: int = 200) -> list[dict[str, Any]]:
    rows = db.exchange_rates.find({"user_id": {"$in": [user_id, None]}}).sort([("date", -1)]).limit(limit)
    return [{**{k: v for k, v in r.items() if k != "_id"}, "id": r["_id"], "mine": r.get("user_id") == user_id} for r in rows]


def refresh_reference_rates(db: Database, base: str) -> dict[str, Any]:
    """Fetch ECB reference rates (no API key, no user data sent)."""
    url = get_settings().fx_provider_url
    if not url:
        raise AppError("fx_disabled", "Automatic exchange-rate updates are disabled on this server.", 503)
    try:
        resp = httpx.get(f"{url}/latest", params={"base": base}, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("FX refresh failed: %s", exc)
        raise AppError("fx_unavailable", "Couldn't reach the exchange-rate service. Enter rates manually or try later.", 503) from exc
    day = data.get("date") or date.today().isoformat()
    ops = []
    for quote, rate in (data.get("rates") or {}).items():
        if quote in SUPPORTED_CURRENCIES:
            ops.append(UpdateOne({"user_id": None, "base": base, "quote": quote, "date": day},
                                 {"$set": {"rate": str(rate), "source": "ecb", "updated_at": utcnow()},
                                  "$setOnInsert": {"_id": new_id()}}, upsert=True))
    if ops:
        db.exchange_rates.bulk_write(ops)
    return {"base": base, "date": day, "count": len(ops), "source": "European Central Bank via Frankfurter"}


def rebase_user(db: Database, user_id: str, new_base: str) -> int:
    """Recompute base-currency values of all postings after a base-currency change."""
    updated = 0
    for t in db.transactions.find({"user_id": user_id}):
        postings = []
        for p in t["postings"]:
            p = dict(p)
            p["base_currency"] = new_base
            if p["currency"] == new_base:
                p.update(base_amount_minor=p["amount_minor"], fx_rate="1", fx_estimated=False)
            else:
                r = rate_for(db, user_id, p["currency"], new_base, t["date"])
                p.update(base_amount_minor=None if r is None else Money(p["amount_minor"], p["currency"]).convert(r, new_base).minor,
                         fx_rate=str(r) if r is not None else None, fx_estimated=True)
            postings.append(p)
        db.transactions.update_one({"_id": t["_id"]}, {"$set": {"postings": postings}})
        updated += 1
    return updated


def refresh_missing_conversions(db: Database, user_id: str) -> int:
    """Fill base amounts for postings that had no rate when they were recorded."""
    fixed = 0
    for t in db.transactions.find({"user_id": user_id, "postings.base_amount_minor": None}):
        postings = []
        for p in t["postings"]:
            p = dict(p)
            if p.get("base_amount_minor") is None:
                r = rate_for(db, user_id, p["currency"], p["base_currency"], t["date"])
                if r is not None:
                    p.update(base_amount_minor=Money(p["amount_minor"], p["currency"]).convert(r, p["base_currency"]).minor, fx_rate=str(r))
                    fixed += 1
            postings.append(p)
        db.transactions.update_one({"_id": t["_id"]}, {"$set": {"postings": postings}})
    return fixed
