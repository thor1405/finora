"""Shared expenses: groups, splits, balances and settlements.

Splitting uses exact integer allocation (``Money.allocate``) so shares always
add up to the expense. Members may be FINORA users (linked by e-mail) or just
names. Only members linked to a FINORA account can see a group. Settling up
records that a payment happened; FINORA doesn't send money.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.core.money import Money, get_currency
from app.db.mongo import new_id, transaction, utcnow
from app.services.users import base_currency, dec

SPLITS = ("equal", "exact", "shares", "percent")


def _member_name(db: Database, uid: str) -> str:
    u = db.users.find_one({"_id": uid})
    return (dec(u.get("full_name")) if u else None) or (u["email"].split("@")[0] if u else "Member")


def get(db: Database, uid: str, gid: str) -> dict[str, Any]:
    g = db.groups.find_one({"_id": gid, "members.user_id": uid})
    if not g:
        raise AppError("not_found", "Group not found.", 404)
    return g


def create(db: Database, user: dict[str, Any], name: str, currency: str | None, members: list[dict[str, Any]]) -> dict[str, Any]:
    cur = (currency or base_currency(user)).upper()
    get_currency(cur)
    ms = [{"id": new_id(), "user_id": user["_id"], "name": _member_name(db, user["_id"])}]
    for m in members[:49]:
        ms.append(_new_member(db, m))
    doc = {"_id": new_id(), "name": name, "currency": cur, "owner_id": user["_id"], "members": ms, "created_at": utcnow()}
    db.groups.insert_one(doc)
    return public(db, user["_id"], doc)


def _new_member(db: Database, m: dict[str, Any]) -> dict[str, Any]:
    linked = None
    if m.get("email"):
        u = db.users.find_one({"email": m["email"].strip().lower()}, {"_id": 1})
        linked = u["_id"] if u else None
    name = (m.get("name") or (m.get("email") or "").split("@")[0] or "Member").strip()[:40]
    return {"id": new_id(), "user_id": linked, "name": name}


def add_member(db: Database, uid: str, gid: str, m: dict[str, Any]) -> dict[str, Any]:
    g = get(db, uid, gid)
    if len(g["members"]) >= 50:
        raise AppError("limit_reached", "Groups can have up to 50 members.", 422)
    member = _new_member(db, m)
    if member["user_id"] and any(x["user_id"] == member["user_id"] for x in g["members"]):
        raise AppError("already_member", "That person is already in the group.", 409)
    db.groups.update_one({"_id": gid}, {"$push": {"members": member}})
    return public(db, uid, get(db, uid, gid))


def list_groups(db: Database, uid: str) -> list[dict[str, Any]]:
    return [public(db, uid, g) for g in db.groups.find({"members.user_id": uid}).sort("created_at", -1)]


def _allocate(amount: int, currency: str, split: str, member_ids: list[str], values: dict[str, Any]) -> dict[str, int]:
    if not member_ids:
        raise AppError("invalid_split", "Choose who shares this expense.", 422)
    if split == "equal":
        parts = Money(amount, currency).allocate([1] * len(member_ids))
        return {m: p.minor for m, p in zip(member_ids, parts, strict=True)}
    if split == "exact":
        alloc = {m: int(values.get(m, 0)) for m in member_ids}
        if sum(alloc.values()) != amount or any(v < 0 for v in alloc.values()):
            raise AppError("invalid_split", "Exact amounts must be positive and add up to the total.", 422)
        return alloc
    if split in ("shares", "percent"):
        ratios = [int(round(float(values.get(m, 0)) * (100 if split == "percent" else 1000))) for m in member_ids]
        if split == "percent" and abs(sum(float(values.get(m, 0)) for m in member_ids) - 100) > 0.01:
            raise AppError("invalid_split", "Percentages must add up to 100.", 422)
        if sum(ratios) <= 0 or any(r < 0 for r in ratios):
            raise AppError("invalid_split", "Shares must be positive.", 422)
        parts = Money(amount, currency).allocate(ratios)
        return {m: p.minor for m, p in zip(member_ids, parts, strict=True)}
    raise AppError("invalid_split", "Unknown split type.", 422)


def add_expense(db: Database, user: dict[str, Any], gid: str, data: dict[str, Any]) -> dict[str, Any]:
    uid = user["_id"]
    g = get(db, uid, gid)
    ids = {m["id"] for m in g["members"]}
    if data["paid_by"] not in ids or any(m not in ids for m in data["member_ids"]):
        raise AppError("invalid_member", "Everyone must be a member of the group.", 422)
    alloc = _allocate(data["amount_minor"], g["currency"], data.get("split", "equal"), data["member_ids"], data.get("values") or {})
    doc = {"_id": new_id(), "group_id": gid, "description": data["description"][:120], "amount_minor": data["amount_minor"],
           "paid_by": data["paid_by"], "split": data.get("split", "equal"), "allocations": alloc,
           "date": data.get("date") or date.today().isoformat(), "created_by": uid, "created_at": utcnow()}
    with transaction(db) as s:
        db.group_expenses.insert_one(doc, session=s)
    if data.get("record_wallet_id"):
        from app.services import ledger

        me = next(m for m in g["members"] if m["user_id"] == uid)
        share = alloc.get(me["id"], 0)
        if share > 0:
            ledger.create_transaction(db, user, {"kind": "expense", "amount_minor": share, "wallet_id": data["record_wallet_id"],
                                                 "date": doc["date"], "description": f"{doc['description']} (my share, {g['name']})",
                                                 "tags": ["shared"], "allow_duplicate": True,
                                                 "idempotency_key": f"group:{doc['_id']}:{uid}"}, source="shared")
    return expense_public(doc)


def delete_expense(db: Database, uid: str, gid: str, eid: str) -> None:
    get(db, uid, gid)
    res = db.group_expenses.delete_one({"_id": eid, "group_id": gid})
    if not res.deleted_count:
        raise AppError("not_found", "Expense not found.", 404)


def settle(db: Database, uid: str, gid: str, from_id: str, to_id: str, amount_minor: int, day: str | None) -> dict[str, Any]:
    g = get(db, uid, gid)
    ids = {m["id"] for m in g["members"]}
    if from_id not in ids or to_id not in ids or from_id == to_id or amount_minor <= 0:
        raise AppError("invalid_settlement", "Choose two different members and a positive amount.", 422)
    doc = {"_id": new_id(), "group_id": gid, "from": from_id, "to": to_id, "amount_minor": amount_minor,
           "date": day or date.today().isoformat(), "created_by": uid, "created_at": utcnow()}
    db.settlements.insert_one(doc)
    return {"id": doc["_id"], "from": from_id, "to": to_id, "amount_minor": amount_minor, "date": doc["date"]}


def balances(db: Database, g: dict[str, Any]) -> dict[str, int]:
    """Positive = the group owes this member; negative = they owe the group."""
    bal: dict[str, int] = defaultdict(int)
    for e in db.group_expenses.find({"group_id": g["_id"]}):
        bal[e["paid_by"]] += e["amount_minor"]
        for m, v in e["allocations"].items():
            bal[m] -= v
    for s in db.settlements.find({"group_id": g["_id"]}):
        bal[s["from"]] += s["amount_minor"]
        bal[s["to"]] -= s["amount_minor"]
    return {m["id"]: bal.get(m["id"], 0) for m in g["members"]}


def simplify(bal: dict[str, int]) -> list[dict[str, Any]]:
    debtors = sorted([[m, -v] for m, v in bal.items() if v < 0], key=lambda x: -x[1])
    creditors = sorted([[m, v] for m, v in bal.items() if v > 0], key=lambda x: -x[1])
    out = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        pay = min(debtors[i][1], creditors[j][1])
        out.append({"from": debtors[i][0], "to": creditors[j][0], "amount_minor": pay})
        debtors[i][1] -= pay
        creditors[j][1] -= pay
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return out


def expense_public(e: dict[str, Any]) -> dict[str, Any]:
    return {"id": e["_id"], "description": e["description"], "amount_minor": e["amount_minor"], "paid_by": e["paid_by"],
            "split": e["split"], "allocations": e["allocations"], "date": e["date"]}


def public(db: Database, uid: str, g: dict[str, Any]) -> dict[str, Any]:
    bal = balances(db, g)
    me = next((m["id"] for m in g["members"] if m["user_id"] == uid), None)
    return {"id": g["_id"], "name": g["name"], "currency": g["currency"], "is_owner": g["owner_id"] == uid, "me": me,
            "members": [{"id": m["id"], "name": m["name"], "linked": bool(m["user_id"]), "balance_minor": bal.get(m["id"], 0)} for m in g["members"]],
            "my_balance_minor": bal.get(me, 0) if me else 0, "settle_up": simplify(bal)}


def detail(db: Database, uid: str, gid: str) -> dict[str, Any]:
    g = get(db, uid, gid)
    out = public(db, uid, g)
    out["expenses"] = [expense_public(e) for e in db.group_expenses.find({"group_id": gid}).sort("date", -1).limit(500)]
    out["settlements"] = [{"id": s["_id"], "from": s["from"], "to": s["to"], "amount_minor": s["amount_minor"], "date": s["date"]}
                          for s in db.settlements.find({"group_id": gid}).sort("date", -1)]
    return out


def leave(db: Database, uid: str, gid: str) -> None:
    g = get(db, uid, gid)
    bal = balances(db, g)
    me = next(m for m in g["members"] if m["user_id"] == uid)
    if bal.get(me["id"], 0) != 0:
        raise AppError("unsettled", "Settle up before leaving the group.", 409)
    if all(m["user_id"] in (None, uid) for m in g["members"]):
        with transaction(db) as s:
            db.group_expenses.delete_many({"group_id": gid}, session=s)
            db.settlements.delete_many({"group_id": gid}, session=s)
            db.groups.delete_one({"_id": gid}, session=s)
        return
    db.groups.update_one({"_id": gid, "members.id": me["id"]}, {"$set": {"members.$.user_id": None}})
