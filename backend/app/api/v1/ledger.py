"""Wallets, categories, transactions, imports and exchange rates."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, File, Form, Query, UploadFile, status

from app.api.deps import Auth, Client, Db
from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.mongo import strip_id
from app.schemas.ledger import (
    BulkIn,
    CategoryIn,
    CategoryPatch,
    ImportCommitIn,
    RateIn,
    ReconcileIn,
    TransactionIn,
    TransactionPatch,
    WalletIn,
    WalletPatch,
)
from app.services import fx, imports, ledger
from app.services.users import base_currency

router = APIRouter(tags=["ledger"])


# --- Wallets -------------------------------------------------------------------------
@router.get("/wallets")
def list_wallets(ctx: Auth, db: Db, as_of: str | None = None) -> dict[str, Any]:
    return ledger.balances_in_base(db, ctx.user, as_of)


@router.post("/wallets", status_code=status.HTTP_201_CREATED)
def create_wallet(body: WalletIn, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    return strip_id(ledger.create_wallet(db, ctx.user, body.model_dump(exclude_none=True), client))


@router.patch("/wallets/{wallet_id}")
def update_wallet(wallet_id: str, body: WalletPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return strip_id(ledger.update_wallet(db, ctx.uid, wallet_id, body.model_dump(exclude_unset=True)))


@router.delete("/wallets/{wallet_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_wallet(wallet_id: str, ctx: Auth, db: Db) -> None:
    ledger.archive_wallet(db, ctx.uid, wallet_id)


@router.post("/wallets/{wallet_id}/reconcile")
def reconcile(wallet_id: str, body: ReconcileIn, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    return ledger.reconcile(db, ctx.user, wallet_id, body.statement_balance_minor, body.as_of, body.apply, client)


# --- Categories ---------------------------------------------------------------------------
@router.get("/categories")
def list_categories(ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return [strip_id(c) for c in ledger.list_categories(db, ctx.uid)]


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def create_category(body: CategoryIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return strip_id(ledger.create_category(db, ctx.uid, body.model_dump()))


@router.patch("/categories/{category_id}")
def update_category(category_id: str, body: CategoryPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return strip_id(ledger.update_category(db, ctx.uid, category_id, body.model_dump(exclude_unset=True)))


@router.delete("/categories/{category_id}")
def delete_category(category_id: str, ctx: Auth, db: Db, reassign_to: str | None = None) -> dict[str, int]:
    return {"moved": ledger.delete_category(db, ctx.uid, category_id, reassign_to)}


# --- Transactions --------------------------------------------------------------------------
@router.get("/transactions")
def list_transactions(
    ctx: Auth, db: Db, q: str | None = None, kind: str | None = None, wallet_id: str | None = None,
    category_id: str | None = None, tag: str | None = None, date_from: str | None = None, date_to: str | None = None,
    min_minor: int | None = None, max_minor: int | None = None, source: str | None = None, merchant_key: str | None = None,
    limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    return ledger.query_transactions(db, ctx.uid, q=q, kind=kind, wallet_id=wallet_id, category_id=category_id, tag=tag,
                                     date_from=date_from, date_to=date_to, min_minor=min_minor, max_minor=max_minor,
                                     source=source, merchant_key=merchant_key, limit=limit, offset=offset)


@router.post("/transactions", status_code=status.HTTP_201_CREATED)
def create_transaction(body: TransactionIn, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    data = body.model_dump(exclude_none=True)
    data["items"] = [i for i in data.get("items", [])]
    return ledger.serialize_transaction(ledger.create_transaction(db, ctx.user, data, client=client))


@router.post("/transactions/bulk", status_code=status.HTTP_201_CREATED)
def bulk_create(body: BulkIn, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    created = ledger.create_bulk(db, ctx.user, [t.model_dump(exclude_none=True) for t in body.transactions], client=client)
    return {"created": len(created), "items": [ledger.serialize_transaction(t) for t in created]}


@router.post("/transactions/check-duplicates")
def check_duplicates(body: TransactionIn, ctx: Auth, db: Db) -> dict[str, Any]:
    built = ledger._build(db, ctx.user, body.model_dump(exclude_none=True))  # noqa: SLF001 - validation only
    return {"possible_duplicates": ledger.find_possible_duplicates(db, ctx.uid, built)}


@router.get("/transactions/{txn_id}")
def get_transaction(txn_id: str, ctx: Auth, db: Db) -> dict[str, Any]:
    return ledger.serialize_transaction(ledger.get_transaction(db, ctx.uid, txn_id))


@router.patch("/transactions/{txn_id}")
def update_transaction(txn_id: str, body: TransactionPatch, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    version = patch.pop("expected_version", None)
    if "items" in patch and patch["items"] is not None:
        patch["items"] = list(patch["items"])
    return ledger.serialize_transaction(ledger.update_transaction(db, ctx.user, txn_id, patch, expected_version=version, client=client))


@router.delete("/transactions/{txn_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(txn_id: str, ctx: Auth, db: Db, client: Client) -> None:
    ledger.delete_transaction(db, ctx.user, txn_id, client)


@router.get("/transactions/{txn_id}/revisions")
def revisions(txn_id: str, ctx: Auth, db: Db) -> list[dict[str, Any]]:
    out = []
    for r in ledger.list_revisions(db, ctx.uid, txn_id):
        r = strip_id(r)
        for side in ("before", "after"):
            if r.get(side):
                r[side].pop("notes", None)
        out.append(r)
    return out


# --- Imports --------------------------------------------------------------------------------
async def _read_upload(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError("file_too_large", f"Files must be under {get_settings().max_upload_mb} MB.", 413)
    if not data:
        raise AppError("empty_file", "The file is empty.", 422)
    return data


@router.post("/imports/preview")
async def import_preview(ctx: Auth, db: Db, wallet_id: str = Form(...), dayfirst: bool = Form(True),
                         file: UploadFile = File(...)) -> dict[str, Any]:
    rate_limit.enforce(f"import:user:{ctx.uid}", "30/3600")
    content = await _read_upload(file)
    rows = imports.parse_file(file.filename or "upload", content, dayfirst)
    return imports.build_preview(db, ctx.user, wallet_id, rows)


@router.post("/imports/commit", status_code=status.HTTP_201_CREATED)
def import_commit(body: ImportCommitIn, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    return imports.commit(db, ctx.user, body.wallet_id, [r.model_dump() for r in body.rows], client)


# --- Exchange rates ---------------------------------------------------------------------------
@router.get("/fx/rates")
def list_rates(ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return fx.list_rates(db, ctx.uid)


@router.post("/fx/rates", status_code=status.HTTP_201_CREATED)
def set_rate(body: RateIn, ctx: Auth, db: Db) -> dict[str, Any]:
    doc = fx.set_rate(db, ctx.uid, body.base.upper(), body.quote.upper(), body.rate, body.date)
    fixed = fx.refresh_missing_conversions(db, ctx.uid)
    return {**{k: v for k, v in doc.items() if k != "user_id"}, "conversions_filled": fixed}


@router.post("/fx/refresh")
def refresh_rates(ctx: Auth, db: Db) -> dict[str, Any]:
    rate_limit.enforce(f"fx:user:{ctx.uid}", "10/3600")
    result = fx.refresh_reference_rates(db, base_currency(ctx.user))
    result["conversions_filled"] = fx.refresh_missing_conversions(db, ctx.uid)
    return result


@router.get("/fx/convert")
def convert(ctx: Auth, db: Db, amount_minor: int, from_ccy: str, to_ccy: str, on: str | None = None) -> dict[str, Any]:
    day = on or date.today().isoformat()
    rate = fx.rate_for(db, ctx.uid, from_ccy.upper(), to_ccy.upper(), day)
    return {"rate": str(rate) if rate is not None else None, "date": day, "estimated": True,
            "amount_minor": fx.convert(db, ctx.uid, amount_minor, from_ccy.upper(), to_ccy.upper(), day)}
