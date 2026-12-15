"""The FINORA ledger: wallets, categories and transactions.

Invariants (all enforced here and covered by tests):

* Money is integer minor units in the wallet's currency; each posting also
  stores its value in the user's base currency with the exact rate used.
* A transaction is ONE document with embedded ``postings`` → every write is
  atomic, a transfer can never be half-applied.
* ``kind`` decides how a transaction is counted. Transfers are never income
  or expense; refunds reduce the spend of the original category.
* Edits never silently overwrite: every create/update/delete stores a revision
  (before/after) and an audit entry. Updates use optimistic concurrency.
* Wallet balances are always computed (opening balance + Σ postings).
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta
from typing import Any

from fastapi import status
from pymongo import ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import AppError
from app.core.money import Money, MoneyError, get_currency
from app.core.request_context import ClientInfo
from app.db.mongo import new_id, transaction, utcnow
from app.services import audit
from app.services.users import base_currency

WALLET_KINDS = ("cash", "bank", "upi", "credit_card", "debit_card", "digital_wallet", "savings", "foreign_currency", "loan", "investment")
LIABILITY_KINDS = ("credit_card", "loan")
TXN_KINDS = ("expense", "income", "transfer", "refund", "adjustment")
PAYMENT_METHODS = ("cash", "upi", "debit_card", "credit_card", "net_banking", "wallet", "cheque", "bank_transfer", "other")

# name, kind, group (needs|wants|savings|income), icon, keywords, tax_deductible, parent
DEFAULT_CATEGORIES: list[tuple[str, str, str, str, list[str], bool, str | None]] = [
    ("Food & Dining", "expense", "wants", "utensils", ["restaurant", "lunch", "dinner", "breakfast", "cafe", "hotel", "dhaba", "khana", "nashta"], False, None),
    ("Food delivery", "expense", "wants", "bike", ["swiggy", "zomato", "delivery", "ubereats", "talabat", "deliveroo"], False, "Food & Dining"),
    ("Coffee & snacks", "expense", "wants", "coffee", ["coffee", "tea", "chai", "snack", "starbucks", "juice"], False, "Food & Dining"),
    ("Groceries", "expense", "needs", "shopping-basket", ["grocery", "groceries", "vegetables", "sabzi", "milk", "doodh", "bigbasket", "blinkit", "zepto", "dmart", "supermarket", "kirana", "lulu", "carrefour"], False, None),
    ("Transport", "expense", "needs", "bus", ["uber", "ola", "auto", "rickshaw", "metro", "bus", "train", "taxi", "cab", "careem", "parking", "toll"], False, None),
    ("Fuel", "expense", "needs", "fuel", ["petrol", "diesel", "fuel", "cng", "gas station", "indian oil", "hp petrol", "bharat petroleum"], False, None),
    ("Rent & Housing", "expense", "needs", "home", ["rent", "kiraya", "maintenance", "society", "housing"], False, None),
    ("Utilities", "expense", "needs", "plug", ["electricity", "bijli", "water", "gas bill", "internet", "broadband", "wifi", "bescom"], False, None),
    ("Bills & Recharge", "expense", "needs", "smartphone", ["recharge", "mobile bill", "postpaid", "prepaid", "jio", "airtel", "dth"], False, None),
    ("Health", "expense", "needs", "heart-pulse", ["doctor", "hospital", "medicine", "pharmacy", "dawai", "clinic", "apollo", "medical", "dentist"], True, None),
    ("Insurance", "expense", "needs", "shield", ["insurance", "premium", "lic", "policy"], True, None),
    ("Education", "expense", "needs", "graduation-cap", ["school", "college", "tuition", "course", "books", "fees", "udemy", "coursera"], True, None),
    ("Shopping", "expense", "wants", "shopping-bag", ["amazon", "flipkart", "myntra", "clothes", "shoes", "mall", "shopping", "noon", "electronics"], False, None),
    ("Entertainment", "expense", "wants", "clapperboard", ["movie", "cinema", "pvr", "concert", "game", "bookmyshow"], False, None),
    ("Subscriptions", "expense", "wants", "repeat", ["netflix", "spotify", "prime", "hotstar", "youtube premium", "subscription", "icloud", "chatgpt", "apple music", "disney"], False, None),
    ("Travel", "expense", "wants", "plane", ["flight", "hotel booking", "airbnb", "trip", "travel", "makemytrip", "irctc", "holiday"], False, None),
    ("Personal care", "expense", "wants", "sparkles", ["salon", "haircut", "spa", "gym", "cosmetics", "parlour"], False, None),
    ("Gifts & Donations", "expense", "wants", "gift", ["gift", "donation", "charity", "temple", "church", "mosque", "zakat"], True, None),
    ("Fees & Charges", "expense", "needs", "receipt", ["fee", "charge", "late fee", "convenience fee", "penalty", "bank charges", "gst on fee"], False, None),
    ("EMI & Loans", "expense", "needs", "landmark", ["emi", "loan", "installment", "instalment"], False, None),
    ("Taxes", "expense", "needs", "scale", ["tax", "income tax", "gst", "tds", "property tax"], False, None),
    ("Other expense", "expense", "wants", "circle-dashed", [], False, None),
    ("Salary", "income", "income", "briefcase", ["salary", "payroll", "tankhwah", "wages", "stipend"], False, None),
    ("Freelance", "income", "income", "laptop", ["freelance", "freelancing", "client", "project", "consulting", "upwork", "fiverr"], False, None),
    ("Business", "income", "income", "store", ["business", "sales", "shop income", "revenue"], False, None),
    ("Interest & dividends", "income", "income", "percent", ["interest", "dividend", "fd interest"], False, None),
    ("Gifts received", "income", "income", "gift", ["gift received", "shagun", "birthday money"], False, None),
    ("Cashback & rewards", "income", "income", "badge-percent", ["cashback", "reward", "rewards"], False, None),
    ("Other income", "income", "income", "circle-dashed", [], False, None),
]


# --- Helpers -------------------------------------------------------------------------

_MERCHANT_NOISE = re.compile(r"\b(pvt|private|ltd|limited|llp|inc|india|co|com|www|payment|payments|upi|pos)\b|[^a-z0-9 ]")


def normalize_merchant(name: str | None) -> str | None:
    if not name:
        return None
    key = _MERCHANT_NOISE.sub(" ", name.lower())
    key = re.sub(r"\d{3,}", " ", key)
    key = " ".join(key.split())
    return key or None


def parse_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise AppError("invalid_date", f"Invalid date: {value}", 422) from exc


def fingerprint(wallet_id: str, kind: str, amount_minor: int, day: str, label: str | None) -> str:
    raw = f"{wallet_id}|{kind}|{amount_minor}|{day}|{(label or '').strip().lower()[:40]}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def _not_found(what: str) -> AppError:
    return AppError("not_found", f"{what} not found.", status.HTTP_404_NOT_FOUND)


# --- Categories ------------------------------------------------------------------------

def seed_default_categories(db: Database, user_id: str) -> None:
    if db.categories.count_documents({"user_id": user_id}, limit=1):
        return
    now, ids, docs = utcnow(), {}, []
    for name, kind, group, icon, keywords, tax, parent in DEFAULT_CATEGORIES:
        cid = new_id()
        ids[name] = cid
        docs.append({
            "_id": cid, "user_id": user_id, "name": name, "kind": kind, "group": group, "icon": icon,
            "keywords": keywords, "tax_deductible": tax, "parent_id": ids.get(parent) if parent else None,
            "system": True, "archived": False, "created_at": now,
        })
    db.categories.insert_many(docs)


def list_categories(db: Database, user_id: str) -> list[dict[str, Any]]:
    return list(db.categories.find({"user_id": user_id, "archived": {"$ne": True}}).sort([("kind", 1), ("name", 1)]))


def get_category(db: Database, user_id: str, category_id: str) -> dict[str, Any]:
    cat = db.categories.find_one({"_id": category_id, "user_id": user_id})
    if not cat:
        raise _not_found("Category")
    return cat


def create_category(db: Database, user_id: str, data: dict[str, Any]) -> dict[str, Any]:
    if data.get("parent_id"):
        parent = get_category(db, user_id, data["parent_id"])
        if parent["kind"] != data["kind"]:
            raise AppError("invalid_parent", "A subcategory must have the same kind as its parent.", 422)
    doc = {"_id": new_id(), "user_id": user_id, "system": False, "archived": False, "created_at": utcnow(),
           "keywords": [], "tax_deductible": False, "icon": "tag", **data}
    db.categories.insert_one(doc)
    return doc


def update_category(db: Database, user_id: str, category_id: str, data: dict[str, Any]) -> dict[str, Any]:
    get_category(db, user_id, category_id)
    return db.categories.find_one_and_update(
        {"_id": category_id, "user_id": user_id}, {"$set": data}, return_document=ReturnDocument.AFTER
    )


def delete_category(db: Database, user_id: str, category_id: str, reassign_to: str | None) -> int:
    cat = get_category(db, user_id, category_id)
    in_use = db.transactions.count_documents({"user_id": user_id, "category_id": category_id})
    if in_use and not reassign_to:
        raise AppError("category_in_use", f"{in_use} transactions use this category. Choose a category to move them to.", 409)
    moved = 0
    with transaction(db) as s:
        if reassign_to:
            target = get_category(db, user_id, reassign_to)
            if target["kind"] != cat["kind"]:
                raise AppError("invalid_reassign", "Move transactions to a category of the same kind.", 422)
            moved = db.transactions.update_many(
                {"user_id": user_id, "category_id": category_id}, {"$set": {"category_id": reassign_to}}, session=s
            ).modified_count
        db.categories.update_many({"user_id": user_id, "parent_id": category_id}, {"$set": {"parent_id": None}}, session=s)
        db.categories.update_one({"_id": category_id}, {"$set": {"archived": True}}, session=s)
    return moved


# --- Wallets ------------------------------------------------------------------------------

def list_wallets(db: Database, user_id: str, include_archived: bool = False) -> list[dict[str, Any]]:
    q: dict[str, Any] = {"user_id": user_id}
    if not include_archived:
        q["archived"] = {"$ne": True}
    return list(db.wallets.find(q).sort("created_at", 1))


def get_wallet(db: Database, user_id: str, wallet_id: str) -> dict[str, Any]:
    w = db.wallets.find_one({"_id": wallet_id, "user_id": user_id})
    if not w:
        raise _not_found("Wallet")
    return w


def create_wallet(db: Database, user: dict[str, Any], data: dict[str, Any], client: ClientInfo | None = None) -> dict[str, Any]:
    currency = (data.get("currency") or base_currency(user)).upper()
    get_currency(currency)
    opening = int(data.get("opening_balance_minor") or 0)
    if data["kind"] in LIABILITY_KINDS and opening > 0:
        opening = -opening  # an amount owed is a negative balance
    doc = {
        "_id": new_id(), "user_id": user["_id"], "name": data["name"], "kind": data["kind"], "currency": currency,
        "opening_balance_minor": opening, "opening_date": data.get("opening_date") or date.today().isoformat(),
        "institution": data.get("institution"), "color": data.get("color") or "#34d399",
        "credit_limit_minor": data.get("credit_limit_minor"), "include_in_net_worth": data.get("include_in_net_worth", True),
        "archived": False, "last_reconciled": None, "created_at": utcnow(),
    }
    db.wallets.insert_one(doc)
    audit.record(db, "wallet.create", user_id=user["_id"], client=client, entity_type="wallet", entity_id=doc["_id"])
    return doc


def update_wallet(db: Database, user_id: str, wallet_id: str, data: dict[str, Any]) -> dict[str, Any]:
    wallet = get_wallet(db, user_id, wallet_id)
    if "currency" in data and data["currency"] != wallet["currency"]:
        if db.transactions.count_documents({"user_id": user_id, "postings.wallet_id": wallet_id}, limit=1):
            raise AppError("currency_locked", "A wallet's currency can't change once it has transactions.", 409)
    if "opening_balance_minor" in data and wallet["kind"] in LIABILITY_KINDS and data["opening_balance_minor"] > 0:
        data["opening_balance_minor"] = -data["opening_balance_minor"]
    return db.wallets.find_one_and_update({"_id": wallet_id}, {"$set": data}, return_document=ReturnDocument.AFTER)


def archive_wallet(db: Database, user_id: str, wallet_id: str) -> None:
    get_wallet(db, user_id, wallet_id)
    db.wallets.update_one({"_id": wallet_id}, {"$set": {"archived": True}})


def wallet_balances(db: Database, user_id: str, as_of: str | None = None) -> dict[str, int]:
    """Balance per wallet (wallet currency, minor units) = opening + Σ postings up to ``as_of``."""
    match: dict[str, Any] = {"user_id": user_id}
    if as_of:
        match["date"] = {"$lte": as_of}
    pipeline = [
        {"$match": match},
        {"$unwind": "$postings"},
        {"$group": {"_id": "$postings.wallet_id", "total": {"$sum": "$postings.amount_minor"}}},
    ]
    sums = {row["_id"]: int(row["total"]) for row in db.transactions.aggregate(pipeline)}
    out: dict[str, int] = {}
    for w in db.wallets.find({"user_id": user_id}):
        opening = w.get("opening_balance_minor", 0) if (not as_of or w.get("opening_date", "") <= as_of) else 0
        out[w["_id"]] = opening + sums.get(w["_id"], 0)
    return out


def balances_in_base(db: Database, user: dict[str, Any], as_of: str | None = None) -> dict[str, Any]:
    """Per-wallet balances plus totals in base currency, flagging estimated conversions."""
    from app.services.fx import convert

    base = base_currency(user)
    raw = wallet_balances(db, user["_id"], as_of)
    wallets, total, assets, liabilities, estimated, unconverted = [], 0, 0, 0, False, []
    for w in list_wallets(db, user["_id"]):
        bal = raw.get(w["_id"], 0)
        conv = convert(db, user["_id"], bal, w["currency"], base, as_of)
        if conv is None:
            unconverted.append(w["name"])
        else:
            estimated = estimated or w["currency"] != base
            if w.get("include_in_net_worth", True):
                total += conv
                if conv >= 0:
                    assets += conv
                else:
                    liabilities += -conv
        wallets.append({
            "id": w["_id"], "name": w["name"], "kind": w["kind"], "currency": w["currency"], "balance_minor": bal,
            "base_balance_minor": conv, "estimated": w["currency"] != base, "color": w.get("color"),
            "credit_limit_minor": w.get("credit_limit_minor"), "last_reconciled": w.get("last_reconciled"),
        })
    return {"base_currency": base, "wallets": wallets, "total_minor": total, "assets_minor": assets,
            "liabilities_minor": liabilities, "estimated": estimated, "unconverted_wallets": unconverted}


# --- Transactions ---------------------------------------------------------------------------

def _posting(db: Database, user: dict[str, Any], wallet: dict[str, Any], amount_minor: int, day: str) -> dict[str, Any]:
    from app.services.fx import rate_for

    base = base_currency(user)
    if wallet["currency"] == base:
        return {"wallet_id": wallet["_id"], "amount_minor": amount_minor, "currency": wallet["currency"],
                "base_currency": base, "base_amount_minor": amount_minor, "fx_rate": "1", "fx_estimated": False}
    rate = rate_for(db, user["_id"], wallet["currency"], base, day)
    base_amount = None
    if rate is not None:
        base_amount = Money(amount_minor, wallet["currency"]).convert(rate, base).minor
    return {"wallet_id": wallet["_id"], "amount_minor": amount_minor, "currency": wallet["currency"], "base_currency": base,
            "base_amount_minor": base_amount, "fx_rate": str(rate) if rate is not None else None, "fx_estimated": True}


def _build(db: Database, user: dict[str, Any], data: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate input and produce the stored representation (without ids/timestamps)."""
    uid = user["_id"]
    kind = data["kind"]
    if kind not in TXN_KINDS:
        raise AppError("invalid_kind", "Unknown transaction kind.", 422)
    amount = int(data["amount_minor"])
    if amount <= 0:
        raise AppError("invalid_amount", "Amount must be greater than zero.", 422)
    day = parse_date(data["date"]).isoformat()
    if day > (date.today() + timedelta(days=366)).isoformat():
        raise AppError("invalid_date", "Date is too far in the future.", 422)
    wallet = get_wallet(db, uid, data["wallet_id"])
    if wallet.get("archived") and not existing:
        raise AppError("wallet_archived", "That wallet is archived.", 409)

    category_id = data.get("category_id")
    if kind in ("transfer", "adjustment"):
        category_id = None
    elif category_id:
        cat = get_category(db, uid, category_id)
        expected = "income" if kind == "income" else "expense"
        if cat["kind"] != expected:
            raise AppError("category_kind_mismatch", f"Choose an {expected} category for this transaction.", 422)

    postings: list[dict[str, Any]]
    to_wallet_id = None
    refund_of = None
    if kind == "expense":
        postings = [_posting(db, user, wallet, -amount, day)]
    elif kind == "income":
        postings = [_posting(db, user, wallet, amount, day)]
    elif kind == "refund":
        refund_of = data.get("refund_of")
        if refund_of:
            original = db.transactions.find_one({"_id": refund_of, "user_id": uid})
            if not original or original["kind"] != "expense":
                raise AppError("invalid_refund", "A refund must point to one of your expenses.", 422)
            prior = sum(t["amount_minor"] for t in db.transactions.find(
                {"user_id": uid, "kind": "refund", "refund_of": refund_of, "_id": {"$ne": (existing or {}).get("_id")}}))
            if original["currency"] != wallet["currency"]:
                raise AppError("invalid_refund", "Refund in the original transaction's currency.", 422)
            if prior + amount > original["amount_minor"]:
                remaining = Money(original["amount_minor"] - prior, original["currency"]).format()
                raise AppError("refund_exceeds_original", f"Refunds can't exceed the original amount ({remaining} remaining).", 422)
            category_id = original.get("category_id")
        postings = [_posting(db, user, wallet, amount, day)]
    elif kind == "transfer":
        to_wallet_id = data.get("to_wallet_id")
        if not to_wallet_id or to_wallet_id == wallet["_id"]:
            raise AppError("invalid_transfer", "Choose two different wallets for a transfer.", 422)
        to_wallet = get_wallet(db, uid, to_wallet_id)
        to_amount = int(data.get("to_amount_minor") or 0)
        if to_wallet["currency"] == wallet["currency"]:
            to_amount = to_amount or amount
            if to_amount != amount:
                raise AppError("invalid_transfer", "Same-currency transfers must move the same amount.", 422)
        elif to_amount <= 0:
            raise AppError("fx_amount_required", f"Enter the amount received in {to_wallet['currency']}.", 422)
        postings = [_posting(db, user, wallet, -amount, day), _posting(db, user, to_wallet, to_amount, day)]
    else:  # adjustment
        direction = data.get("direction", "decrease")
        if not (data.get("description") or "").strip():
            raise AppError("reason_required", "Adjustments need a reason in the description.", 422)
        postings = [_posting(db, user, wallet, amount if direction == "increase" else -amount, day)]

    merchant = (data.get("merchant") or "").strip() or None
    description = (data.get("description") or "").strip() or (merchant or "")
    notes = data.get("notes")
    tags = sorted({t.strip().lower() for t in data.get("tags") or [] if t.strip()})[:20]
    payment_method = data.get("payment_method")
    if payment_method and payment_method not in PAYMENT_METHODS:
        raise AppError("invalid_payment_method", "Unknown payment method.", 422)
    time = data.get("time")
    if time and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time):
        raise AppError("invalid_time", "Time must be HH:MM (24-hour).", 422)
    items = []
    for it in data.get("items") or []:
        items.append({"name": str(it.get("name", ""))[:120], "quantity": float(it.get("quantity") or 1),
                      "unit": it.get("unit"), "amount_minor": int(it.get("amount_minor") or 0)})

    return {
        "kind": kind, "date": day, "time": time, "amount_minor": amount, "currency": wallet["currency"],
        "wallet_id": wallet["_id"], "to_wallet_id": to_wallet_id, "postings": postings,
        "category_id": category_id, "description": description[:300], "merchant": merchant,
        "merchant_key": normalize_merchant(merchant or (description if kind in ("expense", "income") else None)),
        "payment_method": payment_method, "tags": tags,
        "notes": encrypt_str(notes) if notes else None,
        "refund_of": refund_of, "mood": data.get("mood"), "motivation": data.get("motivation"),
        "impulse": bool(data.get("impulse", False)), "items": items, "attachments": data.get("attachments") or [],
        "fingerprint": fingerprint(wallet["_id"], kind, amount, day, merchant or description),
    }


def find_possible_duplicates(db: Database, user_id: str, built: dict[str, Any], exclude_id: str | None = None) -> list[dict[str, Any]]:
    d = date.fromisoformat(built["date"])
    q = {
        "user_id": user_id, "kind": built["kind"], "amount_minor": built["amount_minor"], "wallet_id": built["wallet_id"],
        "date": {"$gte": (d - timedelta(days=1)).isoformat(), "$lte": (d + timedelta(days=1)).isoformat()},
    }
    if exclude_id:
        q["_id"] = {"$ne": exclude_id}
    out = []
    for t in db.transactions.find(q).limit(5):
        same_label = (t.get("merchant_key") or "") == (built.get("merchant_key") or "") or t["fingerprint"] == built["fingerprint"]
        if same_label:
            out.append({"id": t["_id"], "date": t["date"], "description": t.get("description"), "amount_minor": t["amount_minor"]})
    return out


def create_transaction(db: Database, user: dict[str, Any], data: dict[str, Any], *, source: str = "manual",
                       client: ClientInfo | None = None, session: Any = None, run_automation: bool = True) -> dict[str, Any]:
    uid = user["_id"]
    key = data.get("idempotency_key")
    if key:
        existing = db.transactions.find_one({"user_id": uid, "idempotency_key": key})
        if existing:
            return {**existing, "_replayed": True}
    built = _build(db, user, data)
    duplicates = [] if data.get("allow_duplicate") else find_possible_duplicates(db, uid, built)
    now = utcnow()
    doc = {"_id": new_id(), "user_id": uid, **built, "source": source, "idempotency_key": key,
           "import_batch_id": data.get("import_batch_id"), "version": 1, "created_at": now, "updated_at": now}
    try:
        with transaction(db) if session is None else _NullCtx(session) as s:
            db.transactions.insert_one(doc, session=s)
            _revision(db, uid, doc["_id"], "create", None, doc, session=s)
            audit.record(db, "transaction.create", user_id=uid, client=client, entity_type="transaction",
                         entity_id=doc["_id"], details={"kind": doc["kind"], "source": source}, session=s)
    except DuplicateKeyError:
        existing = db.transactions.find_one({"user_id": uid, "idempotency_key": key})
        return {**existing, "_replayed": True}
    if run_automation:
        _after_change(db, user, doc)
    return {**doc, "_possible_duplicates": duplicates}


class _NullCtx:
    def __init__(self, value: Any) -> None:
        self.value = value

    def __enter__(self) -> Any:
        return self.value

    def __exit__(self, *exc: object) -> None:
        return None


def _after_change(db: Database, user: dict[str, Any], doc: dict[str, Any]) -> None:
    """Fire automation hooks; failures never break the ledger write."""
    import logging

    try:
        from app.services.rules import on_transaction

        on_transaction(db, user, doc)
    except Exception:  # pragma: no cover - logged, deliberately non-fatal
        logging.getLogger("finora.rules").exception("Rule evaluation failed")


def create_bulk(db: Database, user: dict[str, Any], items: list[dict[str, Any]], *, source: str = "bulk",
                client: ClientInfo | None = None) -> list[dict[str, Any]]:
    """All-or-nothing creation of many transactions."""
    if not items:
        return []
    if len(items) > 500:
        raise AppError("too_many", "At most 500 transactions per request.", 422)
    # Validate everything first so one bad row rejects the whole batch.
    for i, item in enumerate(items):
        try:
            _build(db, user, item)
        except AppError as exc:
            raise AppError(exc.code, f"Row {i + 1}: {exc.message}", exc.status_code) from exc
    out = []
    with transaction(db) as s:
        for item in items:
            out.append(create_transaction(db, user, {**item, "allow_duplicate": True}, source=source, client=client,
                                          session=s, run_automation=False))
    return out


def get_transaction(db: Database, user_id: str, txn_id: str) -> dict[str, Any]:
    t = db.transactions.find_one({"_id": txn_id, "user_id": user_id})
    if not t:
        raise _not_found("Transaction")
    return t


EDITABLE = ("kind", "amount_minor", "date", "time", "wallet_id", "to_wallet_id", "to_amount_minor", "category_id",
            "description", "merchant", "payment_method", "tags", "notes", "refund_of", "mood", "motivation", "impulse",
            "items", "direction")


def update_transaction(db: Database, user: dict[str, Any], txn_id: str, patch: dict[str, Any], *,
                       expected_version: int | None = None, client: ClientInfo | None = None) -> dict[str, Any]:
    uid = user["_id"]
    current = get_transaction(db, uid, txn_id)
    if expected_version is not None and current["version"] != expected_version:
        raise AppError("version_conflict", "This transaction changed elsewhere. Reload to see the latest version.", 409,
                       details={"current": serialize_transaction(current)})
    merged = {
        "kind": current["kind"], "amount_minor": current["amount_minor"], "date": current["date"], "time": current.get("time"),
        "wallet_id": current["wallet_id"], "to_wallet_id": current.get("to_wallet_id"),
        "to_amount_minor": current["postings"][1]["amount_minor"] if current["kind"] == "transfer" else None,
        "category_id": current.get("category_id"), "description": current.get("description"), "merchant": current.get("merchant"),
        "payment_method": current.get("payment_method"), "tags": current.get("tags"),
        "notes": decrypt_str(current["notes"]) if current.get("notes") else None, "refund_of": current.get("refund_of"),
        "mood": current.get("mood"), "motivation": current.get("motivation"), "impulse": current.get("impulse"),
        "items": current.get("items"),
        "direction": "increase" if current["kind"] == "adjustment" and current["postings"][0]["amount_minor"] > 0 else "decrease",
    }
    merged.update({k: v for k, v in patch.items() if k in EDITABLE})
    built = _build(db, user, merged, existing=current)
    with transaction(db) as s:
        after = db.transactions.find_one_and_update(
            {"_id": txn_id, "user_id": uid, "version": current["version"]},
            {"$set": {**built, "updated_at": utcnow()}, "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER, session=s,
        )
        if after is None:
            raise AppError("version_conflict", "This transaction changed elsewhere. Reload and try again.", 409)
        _revision(db, uid, txn_id, "update", current, after, session=s)
        audit.record(db, "transaction.update", user_id=uid, client=client, entity_type="transaction", entity_id=txn_id,
                     details={"fields": sorted(k for k in patch if k in EDITABLE)}, session=s)
    _after_change(db, user, after)
    return after


def delete_transaction(db: Database, user: dict[str, Any], txn_id: str, client: ClientInfo | None = None) -> None:
    uid = user["_id"]
    current = get_transaction(db, uid, txn_id)
    if db.transactions.count_documents({"user_id": uid, "refund_of": txn_id}):
        raise AppError("has_refunds", "Delete this expense's refunds first.", 409)
    with transaction(db) as s:
        db.transactions.delete_one({"_id": txn_id, "user_id": uid}, session=s)
        _revision(db, uid, txn_id, "delete", current, None, session=s)
        audit.record(db, "transaction.delete", user_id=uid, client=client, entity_type="transaction", entity_id=txn_id, session=s)


def _revision(db: Database, user_id: str, txn_id: str, action: str, before: dict | None, after: dict | None, session: Any) -> None:
    def snap(d: dict | None) -> dict | None:
        if d is None:
            return None
        return {k: v for k, v in d.items() if k not in ("_id", "user_id")}

    db.transaction_revisions.insert_one({
        "_id": new_id(), "user_id": user_id, "transaction_id": txn_id, "action": action,
        "before": snap(before), "after": snap(after), "created_at": utcnow(),
    }, session=session)


def list_revisions(db: Database, user_id: str, txn_id: str) -> list[dict[str, Any]]:
    return list(db.transaction_revisions.find({"user_id": user_id, "transaction_id": txn_id}).sort("created_at", 1))


def query_transactions(db: Database, user_id: str, *, q: str | None = None, kind: str | None = None,
                       wallet_id: str | None = None, category_id: str | None = None, tag: str | None = None,
                       date_from: str | None = None, date_to: str | None = None, min_minor: int | None = None,
                       max_minor: int | None = None, source: str | None = None, merchant_key: str | None = None,
                       limit: int = 50, offset: int = 0) -> dict[str, Any]:
    f: dict[str, Any] = {"user_id": user_id}
    if kind:
        f["kind"] = {"$in": kind.split(",")}
    if wallet_id:
        f["postings.wallet_id"] = wallet_id
    if category_id:
        sub = [c["_id"] for c in db.categories.find({"user_id": user_id, "parent_id": category_id}, {"_id": 1})]
        f["category_id"] = {"$in": [category_id, *sub]}
    if tag:
        f["tags"] = tag.lower()
    if merchant_key:
        f["merchant_key"] = merchant_key
    if source:
        f["source"] = source
    if date_from or date_to:
        f["date"] = {k: v for k, v in (("$gte", date_from), ("$lte", date_to)) if v}
    if min_minor is not None or max_minor is not None:
        f["amount_minor"] = {k: v for k, v in (("$gte", min_minor), ("$lte", max_minor)) if v is not None}
    if q:
        rx = {"$regex": re.escape(q.strip()[:80]), "$options": "i"}
        f["$or"] = [{"description": rx}, {"merchant": rx}, {"tags": rx}]
    total = db.transactions.count_documents(f)
    rows = db.transactions.find(f).sort([("date", -1), ("time", -1), ("created_at", -1)]).skip(offset).limit(min(limit, 500))
    return {"total": total, "items": [serialize_transaction(t) for t in rows]}


def serialize_transaction(t: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in t.items() if k not in ("_id", "user_id", "notes", "_possible_duplicates", "_replayed")}
    out["id"] = t["_id"]
    out["notes"] = decrypt_str(t["notes"]) if t.get("notes") else None
    if "_possible_duplicates" in t:
        out["possible_duplicates"] = t["_possible_duplicates"]
    if t.get("_replayed"):
        out["replayed"] = True
    return out


# --- Reconciliation -----------------------------------------------------------------------------

def reconcile(db: Database, user: dict[str, Any], wallet_id: str, statement_balance_minor: int, as_of: str,
              apply: bool, client: ClientInfo | None = None) -> dict[str, Any]:
    wallet = get_wallet(db, user["_id"], wallet_id)
    computed = wallet_balances(db, user["_id"], as_of).get(wallet_id, 0)
    diff = statement_balance_minor - computed
    adjustment = None
    if apply and diff != 0:
        adjustment = create_transaction(db, user, {
            "kind": "adjustment", "wallet_id": wallet_id, "amount_minor": abs(diff), "date": as_of,
            "direction": "increase" if diff > 0 else "decrease",
            "description": f"Reconciliation to statement balance {Money(statement_balance_minor, wallet['currency']).format()}",
            "allow_duplicate": True,
        }, source="reconciliation", client=client)
    if apply:
        db.wallets.update_one({"_id": wallet_id}, {"$set": {"last_reconciled": {"date": as_of, "balance_minor": statement_balance_minor}}})
    return {"wallet_id": wallet_id, "as_of": as_of, "computed_balance_minor": computed,
            "statement_balance_minor": statement_balance_minor, "difference_minor": diff, "currency": wallet["currency"],
            "adjustment_id": adjustment["_id"] if adjustment else None, "reconciled": apply}


def validate_money_input(amount: str | int, currency: str) -> int:
    try:
        return Money.from_decimal(str(amount), currency).minor
    except MoneyError as exc:
        raise AppError("invalid_amount", str(exc), 422) from exc
