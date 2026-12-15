"""Rules engine: "when a transaction matches these conditions, do these actions".

Conditions are a tree of AND/OR groups (max depth 3) over transaction fields.
Actions only change data inside FINORA (category, tags, flags, notifications);
rules never move money or contact anyone. Every evaluation that matches is
recorded in ``rule_runs`` so you can see what a rule did.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from pymongo import ReturnDocument
from pymongo.database import Database

from app.core.errors import AppError
from app.db.mongo import new_id, utcnow

log = logging.getLogger("finora.rules")

FIELDS = {
    "amount_minor": "number", "kind": "text", "category_id": "text", "merchant": "text", "description": "text",
    "payment_method": "text", "wallet_id": "text", "tags": "list", "weekday": "number", "hour": "number", "source": "text",
    "currency": "text",
}
OPERATORS = {
    "number": ("eq", "neq", "gt", "gte", "lt", "lte", "between"),
    "text": ("eq", "neq", "contains", "not_contains", "starts_with", "in", "is_empty", "not_empty"),
    "list": ("contains", "not_contains", "is_empty", "not_empty"),
}
ACTIONS = ("set_category", "add_tag", "remove_tag", "set_payment_method", "mark_impulse", "notify")
MAX_DEPTH = 3
MAX_CONDITIONS = 25


def _value(t: dict[str, Any], field: str) -> Any:
    if field == "weekday":
        return date.fromisoformat(t["date"]).weekday()
    if field == "hour":
        return int(t["time"][:2]) if t.get("time") else None
    if field == "merchant":
        return t.get("merchant") or ""
    return t.get(field)


def _check(cond: dict[str, Any], t: dict[str, Any]) -> bool:
    field, op, want = cond["field"], cond["operator"], cond.get("value")
    v = _value(t, field)
    kind = FIELDS[field]
    if op == "is_empty":
        return not v
    if op == "not_empty":
        return bool(v)
    if kind == "number":
        if v is None:
            return False
        if op == "between":
            lo, hi = want
            return lo <= v <= hi
        return {"eq": v == want, "neq": v != want, "gt": v > want, "gte": v >= want, "lt": v < want, "lte": v <= want}[op]
    if kind == "list":
        items = [str(x).lower() for x in (v or [])]
        return (str(want).lower() in items) if op == "contains" else (str(want).lower() not in items)
    s = str(v or "").lower()
    if op == "in":
        return s in [str(x).lower() for x in (want or [])]
    w = str(want or "").lower()
    return {"eq": s == w, "neq": s != w, "contains": w in s, "not_contains": w not in s, "starts_with": s.startswith(w)}[op]


def evaluate(node: dict[str, Any], t: dict[str, Any]) -> bool:
    if "field" in node:
        return _check(node, t)
    results = (evaluate(child, t) for child in node.get("items", []))
    return all(results) if node.get("op", "all") == "all" else any(results)


def validate(db: Database, uid: str, data: dict[str, Any]) -> None:
    count = 0

    def walk(node: dict[str, Any], depth: int) -> None:
        nonlocal count
        if "field" in node:
            count += 1
            if node["field"] not in FIELDS:
                raise AppError("invalid_rule", f"Unknown field '{node['field']}'.", 422)
            if node["operator"] not in OPERATORS[FIELDS[node["field"]]]:
                raise AppError("invalid_rule", f"Operator '{node['operator']}' doesn't work with {node['field']}.", 422)
            if FIELDS[node["field"]] == "number" and node["operator"] not in ("is_empty", "not_empty"):
                val = node.get("value")
                ok = (isinstance(val, list) and len(val) == 2 and all(isinstance(x, (int, float)) for x in val)) if node["operator"] == "between" \
                    else isinstance(val, (int, float))
                if not ok:
                    raise AppError("invalid_rule", f"'{node['field']}' needs a number.", 422)
            return
        if depth > MAX_DEPTH:
            raise AppError("invalid_rule", "Conditions can be nested at most three levels deep.", 422)
        if node.get("op", "all") not in ("all", "any"):
            raise AppError("invalid_rule", "Groups must be 'all' (AND) or 'any' (OR).", 422)
        if not node.get("items"):
            raise AppError("invalid_rule", "A condition group can't be empty.", 422)
        for child in node["items"]:
            walk(child, depth + 1)

    walk(data["conditions"], 1)
    if count > MAX_CONDITIONS:
        raise AppError("invalid_rule", f"At most {MAX_CONDITIONS} conditions per rule.", 422)
    if not data.get("actions"):
        raise AppError("invalid_rule", "Add at least one action.", 422)
    for a in data["actions"]:
        if a.get("type") not in ACTIONS:
            raise AppError("invalid_rule", f"Unknown action '{a.get('type')}'.", 422)
        if a["type"] == "set_category":
            if not db.categories.find_one({"_id": (a.get("params") or {}).get("category_id"), "user_id": uid}):
                raise AppError("invalid_rule", "Choose one of your categories.", 422)
        if a["type"] in ("add_tag", "remove_tag") and not (a.get("params") or {}).get("tag"):
            raise AppError("invalid_rule", "Tag actions need a tag.", 422)
        if a["type"] == "notify" and not (a.get("params") or {}).get("title"):
            raise AppError("invalid_rule", "Notifications need a title.", 422)


def get(db: Database, uid: str, rid: str) -> dict[str, Any]:
    r = db.rules.find_one({"_id": rid, "user_id": uid})
    if not r:
        raise AppError("not_found", "Rule not found.", 404)
    return r


def create(db: Database, uid: str, data: dict[str, Any]) -> dict[str, Any]:
    validate(db, uid, data)
    doc = {"_id": new_id(), "user_id": uid, "enabled": True, "priority": 100, "trigger": "transaction_created",
           "run_count": 0, "last_matched_at": None, "created_at": utcnow(), **data}
    db.rules.insert_one(doc)
    return doc


def update(db: Database, uid: str, rid: str, patch: dict[str, Any]) -> dict[str, Any]:
    cur = get(db, uid, rid)
    merged = {**cur, **patch}
    validate(db, uid, merged)
    db.rules.update_one({"_id": rid}, {"$set": patch})
    return get(db, uid, rid)


def delete(db: Database, uid: str, rid: str) -> None:
    get(db, uid, rid)
    db.rules.delete_one({"_id": rid})
    db.rule_runs.delete_many({"user_id": uid, "rule_id": rid})


def _apply(db: Database, user: dict[str, Any], rule: dict[str, Any], t: dict[str, Any]) -> list[str]:
    from app.services import notifications

    uid = user["_id"]
    sets: dict[str, Any] = {}
    applied = []
    tags = set(t.get("tags") or [])
    for a in rule["actions"]:
        p = a.get("params") or {}
        if a["type"] == "set_category" and t["kind"] in ("expense", "income", "refund"):
            cat = db.categories.find_one({"_id": p["category_id"], "user_id": uid})
            if cat and cat["kind"] == ("income" if t["kind"] == "income" else "expense") and t.get("category_id") != cat["_id"]:
                sets["category_id"] = cat["_id"]
                applied.append(f"category → {cat['name']}")
        elif a["type"] == "add_tag" and p["tag"].lower() not in tags:
            tags.add(p["tag"].strip().lower()[:30])
            applied.append(f"tag +{p['tag']}")
        elif a["type"] == "remove_tag" and p["tag"].lower() in tags:
            tags.discard(p["tag"].lower())
            applied.append(f"tag −{p['tag']}")
        elif a["type"] == "set_payment_method" and p.get("payment_method"):
            sets["payment_method"] = p["payment_method"]
            applied.append(f"payment → {p['payment_method']}")
        elif a["type"] == "mark_impulse" and not t.get("impulse"):
            sets["impulse"] = True
            applied.append("marked impulse")
        elif a["type"] == "notify":
            notifications.notify(db, uid, "rule", p["title"], p.get("message", ""), link=f"/transactions?id={t['_id']}",
                                 dedupe_key=f"rule:{rule['_id']}:{t['_id']}")
            applied.append("notified")
    if tags != set(t.get("tags") or []):
        sets["tags"] = sorted(tags)
    if sets:
        after = db.transactions.find_one_and_update({"_id": t["_id"], "user_id": uid}, {"$set": {**sets, "updated_at": utcnow()},
                                                                                         "$inc": {"version": 1}},
                                                    return_document=ReturnDocument.AFTER)
        if after:
            db.transaction_revisions.insert_one({"_id": new_id(), "user_id": uid, "transaction_id": t["_id"], "action": "rule",
                                                 "before": {k: t.get(k) for k in sets}, "after": sets,
                                                 "rule_id": rule["_id"], "created_at": utcnow()})
            t.update(sets)
            t["version"] = after["version"]
    return applied


def on_transaction(db: Database, user: dict[str, Any], t: dict[str, Any]) -> list[dict[str, Any]]:
    """Run enabled transaction rules in priority order. Later rules see earlier rules' changes."""
    results = []
    for rule in db.rules.find({"user_id": user["_id"], "enabled": True, "trigger": "transaction_created"}).sort("priority", 1):
        try:
            if not evaluate(rule["conditions"], t):
                continue
            applied = _apply(db, user, rule, t)
            db.rules.update_one({"_id": rule["_id"]}, {"$inc": {"run_count": 1}, "$set": {"last_matched_at": utcnow()}})
            db.rule_runs.insert_one({"_id": new_id(), "user_id": user["_id"], "rule_id": rule["_id"], "transaction_id": t["_id"],
                                     "actions": applied, "created_at": utcnow()})
            results.append({"rule_id": rule["_id"], "actions": applied})
            if rule.get("stop_processing"):
                break
        except Exception:  # noqa: BLE001 - one broken rule must not stop the others
            log.exception("Rule %s failed", rule["_id"])
    return results


def dry_run(db: Database, uid: str, data: dict[str, Any], limit: int = 200) -> dict[str, Any]:
    validate(db, uid, data)
    matches = []
    scanned = 0
    for t in db.transactions.find({"user_id": uid}, {"notes": 0}).sort("date", -1).limit(limit):
        scanned += 1
        if evaluate(data["conditions"], t):
            matches.append({"id": t["_id"], "date": t["date"], "description": t.get("description"), "amount_minor": t["amount_minor"]})
    return {"scanned": scanned, "matched": len(matches), "examples": matches[:20]}


def apply_to_existing(db: Database, user: dict[str, Any], rid: str, limit: int = 1000) -> int:
    rule = get(db, user["_id"], rid)
    n = 0
    for t in db.transactions.find({"user_id": user["_id"]}, {"notes": 0}).sort("date", -1).limit(limit):
        if evaluate(rule["conditions"], t) and _apply(db, user, rule, t):
            n += 1
    return n


def history(db: Database, uid: str, rid: str | None = None) -> list[dict[str, Any]]:
    f: dict[str, Any] = {"user_id": uid}
    if rid:
        f["rule_id"] = rid
    return [{"id": r["_id"], "rule_id": r["rule_id"], "transaction_id": r["transaction_id"], "actions": r["actions"],
             "created_at": r["created_at"]} for r in db.rule_runs.find(f).sort("created_at", -1).limit(200)]
