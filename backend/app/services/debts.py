"""Debts: amortisation, payoff strategies (snowball / avalanche) and prepayment analysis.

Interest is computed monthly on the outstanding balance at annual_rate / 12,
rounded to the minor unit. These are estimates; lenders may compute interest
daily or charge fees, so actual figures can differ.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.db.mongo import new_id, transaction, utcnow
from app.services import txview
from app.services.users import base_currency

DEBT_KINDS = ("home_loan", "car_loan", "personal_loan", "education_loan", "credit_card", "bnpl", "informal", "other")
MAX_MONTHS = 600


def _interest(balance: int, annual_pct: float) -> int:
    return int((Decimal(balance) * Decimal(str(annual_pct)) / Decimal(1200)).quantize(Decimal(1), ROUND_HALF_UP))


def get(db: Database, uid: str, did: str) -> dict[str, Any]:
    d = db.debts.find_one({"_id": did, "user_id": uid})
    if not d:
        raise AppError("not_found", "Debt not found.", 404)
    return d


def create(db: Database, user: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    if data.get("kind", "other") not in DEBT_KINDS:
        raise AppError("invalid_kind", "Unknown debt type.", 422)
    doc = {"_id": new_id(), "user_id": user["_id"], "kind": "other", "currency": base_currency(user), "closed": False,
           "created_at": utcnow(), **data}
    doc.setdefault("balance_minor", doc.get("principal_minor", 0))
    db.debts.insert_one(doc)
    return doc


def update(db: Database, uid: str, did: str, patch: dict[str, Any]) -> dict[str, Any]:
    get(db, uid, did)
    db.debts.update_one({"_id": did}, {"$set": patch})
    return get(db, uid, did)


def delete(db: Database, uid: str, did: str) -> None:
    get(db, uid, did)
    with transaction(db) as s:
        db.debt_payments.delete_many({"user_id": uid, "debt_id": did}, session=s)
        db.debts.delete_one({"_id": did}, session=s)


def record_payment(db: Database, user: dict[str, Any], did: str, amount_minor: int, day: str, wallet_id: str | None = None,
                   client: Any = None) -> dict[str, Any]:
    """Record a payment; splits interest/principal for the month and optionally logs the expense in a wallet."""
    uid = user["_id"]
    d = get(db, uid, did)
    if amount_minor <= 0:
        raise AppError("invalid_amount", "Payment must be greater than zero.", 422)
    # A month's interest is charged once: later payments in the same month go entirely to principal.
    month = day[:7]
    already = sum(p.get("interest_minor", 0) for p in db.debt_payments.find(
        {"user_id": uid, "debt_id": did, "date": {"$regex": f"^{month}"}}, {"interest_minor": 1}))
    month_interest = max(_interest(d["balance_minor"], d.get("annual_rate_pct", 0)) - already, 0)
    interest = min(month_interest, amount_minor)
    principal = min(amount_minor - interest, d["balance_minor"])
    txn_id = None
    if wallet_id:
        from app.services import ledger

        emi = next((c["_id"] for c in db.categories.find({"user_id": uid, "name": "EMI & Loans"})), None)
        t = ledger.create_transaction(db, user, {"kind": "expense", "amount_minor": amount_minor, "wallet_id": wallet_id,
                                                 "date": day, "category_id": emi, "description": f"Payment: {d['name']}",
                                                 "merchant": d.get("lender"), "allow_duplicate": True,
                                                 "idempotency_key": f"debt:{did}:{day}:{amount_minor}"},
                                      source="debt", client=client)
        txn_id = t["_id"]
    with transaction(db) as s:
        new_bal = d["balance_minor"] - principal
        db.debts.update_one({"_id": did}, {"$set": {"balance_minor": new_bal, "closed": new_bal <= 0}}, session=s)
        db.debt_payments.insert_one({"_id": new_id(), "user_id": uid, "debt_id": did, "amount_minor": amount_minor,
                                     "interest_minor": interest, "principal_minor": principal, "date": day,
                                     "transaction_id": txn_id, "created_at": utcnow()}, session=s)
    return {"interest_minor": interest, "principal_minor": principal, "balance_minor": d["balance_minor"] - principal,
            "transaction_id": txn_id}


def schedule(balance: int, annual_pct: float, payment: int, extra: int = 0, lump_sum: int = 0, start: date | None = None
             ) -> dict[str, Any]:
    start = start or date.today().replace(day=1)
    bal = max(balance - lump_sum, 0)
    rows, total_interest, month = [], 0, 0
    if bal and payment + extra <= _interest(bal, annual_pct):
        return {"months": None, "total_interest_minor": None, "rows": [], "never_paid_off": True,
                "message": "The payment doesn't cover the monthly interest, so the balance never goes down."}
    while bal > 0 and month < MAX_MONTHS:
        month += 1
        interest = _interest(bal, annual_pct)
        pay = min(payment + extra, bal + interest)
        principal = pay - interest
        bal -= principal
        total_interest += interest
        rows.append({"month": txview.add_months(start, month).strftime("%Y-%m"), "payment_minor": pay,
                     "interest_minor": interest, "principal_minor": principal, "balance_minor": bal})
    return {"months": month, "total_interest_minor": total_interest, "rows": rows, "never_paid_off": bal > 0,
            "payoff_month": rows[-1]["month"] if rows else None}


def prepayment(d: dict[str, Any], extra_monthly: int = 0, lump_sum: int = 0) -> dict[str, Any]:
    base = schedule(d["balance_minor"], d.get("annual_rate_pct", 0), d.get("min_payment_minor", 0))
    alt = schedule(d["balance_minor"], d.get("annual_rate_pct", 0), d.get("min_payment_minor", 0), extra_monthly, lump_sum)
    saved = None if base["never_paid_off"] or alt["never_paid_off"] else base["total_interest_minor"] - alt["total_interest_minor"]
    return {"baseline": {k: v for k, v in base.items() if k != "rows"}, "with_prepayment": {k: v for k, v in alt.items() if k != "rows"},
            "interest_saved_minor": saved,
            "months_saved": None if saved is None else base["months"] - alt["months"], "estimate": True}


def strategy(debts: list[dict[str, Any]], method: str, extra_monthly: int = 0) -> dict[str, Any]:
    """Simulate paying all debts: minimums on each, extra (plus freed-up minimums) to the target debt."""
    if method not in ("snowball", "avalanche"):
        raise AppError("invalid_strategy", "Strategy must be snowball or avalanche.", 422)
    state = [{"id": d["_id"], "name": d["name"], "bal": d["balance_minor"], "rate": d.get("annual_rate_pct", 0),
              "min": d.get("min_payment_minor", 0)} for d in debts if d["balance_minor"] > 0]
    budget = sum(s["min"] for s in state) + extra_monthly
    order_key = (lambda s: (s["bal"], -s["rate"])) if method == "snowball" else (lambda s: (-s["rate"], s["bal"]))
    month, total_interest, payoff = 0, 0, {}
    start = date.today().replace(day=1)
    while any(s["bal"] > 0 for s in state) and month < MAX_MONTHS:
        month += 1
        for s in state:
            if s["bal"] > 0:
                i = _interest(s["bal"], s["rate"])
                s["bal"] += i
                total_interest += i
        left = budget
        for s in state:
            if s["bal"] > 0:
                pay = min(s["min"], s["bal"], left)
                s["bal"] -= pay
                left -= pay
        for s in sorted([s for s in state if s["bal"] > 0], key=order_key):
            pay = min(left, s["bal"])
            s["bal"] -= pay
            left -= pay
            if left <= 0:
                break
        for s in state:
            if s["bal"] <= 0 and s["id"] not in payoff:
                payoff[s["id"]] = txview.add_months(start, month).strftime("%Y-%m")
        if month > 1 and left == budget:  # nothing could be paid: stuck
            break
    done = all(s["bal"] <= 0 for s in state)
    return {"method": method, "months": month if done else None, "total_interest_minor": total_interest if done else None,
            "debt_free_month": txview.add_months(start, month).strftime("%Y-%m") if done else None,
            "order": [{"id": s["id"], "name": s["name"], "paid_off": payoff.get(s["id"])} for s in sorted(state, key=lambda s: payoff.get(s["id"], "9999"))],
            "monthly_budget_minor": budget, "feasible": done,
            "message": None if done else "With these payments some debts are never paid off. Increase the monthly amount."}


def overview(db: Database, user: dict[str, Any], extra_monthly: int = 0) -> dict[str, Any]:
    uid = user["_id"]
    debts = list(db.debts.find({"user_id": uid, "closed": {"$ne": True}}))
    rows = []
    for d in debts:
        sch = schedule(d["balance_minor"], d.get("annual_rate_pct", 0), d.get("min_payment_minor", 0))
        rows.append({"id": d["_id"], "name": d["name"], "kind": d.get("kind"), "lender": d.get("lender"),
                     "principal_minor": d.get("principal_minor"), "balance_minor": d["balance_minor"],
                     "annual_rate_pct": d.get("annual_rate_pct", 0), "min_payment_minor": d.get("min_payment_minor", 0),
                     "due_day": d.get("due_day"), "payoff_month": sch.get("payoff_month"), "months_left": sch["months"],
                     "remaining_interest_minor": sch["total_interest_minor"], "never_paid_off": sch["never_paid_off"]})
    total = sum(d["balance_minor"] for d in debts)
    return {"debts": rows, "total_minor": total, "monthly_minimum_minor": sum(d.get("min_payment_minor", 0) for d in debts),
            "snowball": strategy(debts, "snowball", extra_monthly) if debts else None,
            "avalanche": strategy(debts, "avalanche", extra_monthly) if debts else None,
            "currency": base_currency(user), "estimate_note": "Interest is estimated monthly; lenders' figures may differ."}
