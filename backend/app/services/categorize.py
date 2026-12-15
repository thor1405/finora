"""Category suggestion: the user's own history first, then keyword rules."""

from __future__ import annotations

import re
from typing import Any

from pymongo.database import Database

from app.services.ledger import normalize_merchant


class Categorizer:
    """Loads a user's categories and merchant history once; suggests per text."""

    def __init__(self, db: Database, user_id: str) -> None:
        self.categories = list(db.categories.find({"user_id": user_id, "archived": {"$ne": True}}))
        self.by_id = {c["_id"]: c for c in self.categories}
        self.by_name = {c["name"].lower(): c for c in self.categories}
        # merchant_key -> most frequent category in the user's ledger
        self.history: dict[str, str] = {}
        pipeline = [
            {"$match": {"user_id": user_id, "merchant_key": {"$ne": None}, "category_id": {"$ne": None}}},
            {"$group": {"_id": {"m": "$merchant_key", "c": "$category_id"}, "n": {"$sum": 1}}},
            {"$sort": {"n": -1}},
        ]
        for row in db.transactions.aggregate(pipeline):
            self.history.setdefault(row["_id"]["m"], row["_id"]["c"])
        # longest keywords first so "gas bill" beats "gas"
        self.keywords: list[tuple[str, dict[str, Any]]] = sorted(
            ((kw.lower(), c) for c in self.categories for kw in c.get("keywords", [])), key=lambda x: -len(x[0])
        )

    def suggest(self, text: str, kind: str = "expense", merchant: str | None = None) -> dict[str, Any] | None:
        want = "income" if kind == "income" else "expense"
        key = normalize_merchant(merchant or text)
        if key and key in self.history:
            cat = self.by_id.get(self.history[key])
            if cat and cat["kind"] == want:
                return {"category_id": cat["_id"], "name": cat["name"], "confidence": 0.9, "reason": "Matches your past transactions"}
        lowered = f" {text.lower()} "
        for kw, cat in self.keywords:
            if cat["kind"] == want and re.search(rf"(?<![a-z]){re.escape(kw)}(?![a-z])", lowered):
                return {"category_id": cat["_id"], "name": cat["name"], "confidence": 0.7, "reason": f"Keyword “{kw}”"}
        fallback = self.by_name.get("other income" if want == "income" else "other expense")
        if fallback:
            return {"category_id": fallback["_id"], "name": fallback["name"], "confidence": 0.2, "reason": "No match; please review"}
        return None
