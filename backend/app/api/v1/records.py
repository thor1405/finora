"""Reports, document vault, shared expenses, alert imports, integration status (phase 9) and demo (phase 10)."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import Auth, Db
from app.api.v1.ledger import _read_upload
from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import AppError
from app.services import alerts_import, groups, imports, llm, receipts, reports, txview, vault

router = APIRouter(tags=["records"])
Day = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _download(content: bytes, filename: str, media_type: str) -> Response:
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}", "X-Content-Type-Options": "nosniff"})


# --- Reports -----------------------------------------------------------------------------------

@router.get("/reports/summary")
def report_summary(ctx: Auth, db: Db, start: Day, end: Day) -> dict[str, Any]:
    rep = reports.build(db, ctx.user, start, end)
    rep["transaction_count"] = len(rep.pop("transactions"))
    return rep


@router.get("/reports/export")
def report_export(ctx: Auth, db: Db, format: Literal["pdf", "csv", "xlsx"] = "pdf", start: Day | None = None, end: Day | None = None,
                  month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$")) -> Response:
    rate_limit.enforce(f"report:user:{ctx.uid}", "30/3600")
    if month:
        s, e = txview.month_bounds(date.fromisoformat(month + "-01"))
        start, end = s.isoformat(), e.isoformat()
    if not (start and end):
        raise AppError("dates_required", "Choose a month or a start and end date.", 422)
    if start > end:
        start, end = end, start
    rep = reports.build(db, ctx.user, start, end)
    name = f"finora-{start}-to-{end}"
    if format == "csv":
        return _download(reports.to_csv(rep), f"{name}.csv", "text/csv; charset=utf-8")
    if format == "xlsx":
        return _download(reports.to_xlsx(rep), f"{name}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return _download(reports.to_pdf(rep), f"{name}.pdf", "application/pdf")


# --- Document vault ---------------------------------------------------------------------------------

@router.get("/documents")
def list_documents(ctx: Auth, db: Db, kind: str | None = None, q: str | None = Query(None, max_length=80)) -> dict[str, Any]:
    return {"items": vault.list_documents(db, ctx.uid, kind, q), "expiring": vault.expiring(db, ctx.uid, 30), "kinds": vault.DOC_KINDS}


@router.post("/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(ctx: Auth, db: Db, file: UploadFile = File(...), kind: str = Form("other"), tags: str = Form(""),
                          expires_on: str | None = Form(None), transaction_id: str | None = Form(None),
                          note: str | None = Form(None)) -> dict[str, Any]:
    rate_limit.enforce(f"vault:user:{ctx.uid}", "120/3600")
    if expires_on:
        try:
            date.fromisoformat(expires_on)
        except ValueError as exc:
            raise AppError("invalid_date", "Expiry must be YYYY-MM-DD.", 422) from exc
    content = await _read_upload(file)
    doc = vault.store(db, ctx.uid, file.filename or "document", content, kind=kind, tags=[t for t in tags.split(",") if t][:20],
                      expires_on=expires_on or None, transaction_id=transaction_id or None, note=(note or "")[:300] or None)
    return {**vault.public(doc), "duplicate": doc.get("_duplicate", False)}


class DocPatch(Strict):
    kind: str | None = None
    tags: list[str] | None = Field(default=None, max_length=20)
    expires_on: Day | None = None
    note: str | None = Field(default=None, max_length=300)
    transaction_id: str | None = None


@router.patch("/documents/{doc_id}")
def update_document(doc_id: str, body: DocPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return vault.public(vault.update(db, ctx.uid, doc_id, body.model_dump(exclude_unset=True)))


@router.get("/documents/{doc_id}/download")
def download_document(doc_id: str, ctx: Auth, db: Db) -> Response:
    doc, content = vault.read(db, ctx.uid, doc_id)
    return _download(content, doc["filename"], doc["content_type"])


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(doc_id: str, ctx: Auth, db: Db) -> None:
    vault.delete(db, ctx.uid, doc_id)


# --- Shared expenses -----------------------------------------------------------------------------------

class MemberIn(Strict):
    name: Annotated[str, StringConstraints(max_length=40)] | None = None
    email: Annotated[str, StringConstraints(max_length=254)] | None = None


class GroupIn(Strict):
    name: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    members: list[MemberIn] = Field(default_factory=list, max_length=49)


class GroupExpenseIn(Strict):
    description: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    amount_minor: int = Field(gt=0, le=10**15)
    paid_by: str
    member_ids: list[str] = Field(min_length=1, max_length=50)
    split: Literal["equal", "exact", "shares", "percent"] = "equal"
    values: dict[str, float] = Field(default_factory=dict)
    date: Day | None = None
    record_wallet_id: str | None = None


class SettleIn(Strict):
    from_member: str
    to_member: str
    amount_minor: int = Field(gt=0, le=10**15)
    date: Day | None = None


@router.get("/groups")
def list_groups(ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return groups.list_groups(db, ctx.uid)


@router.post("/groups", status_code=status.HTTP_201_CREATED)
def create_group(body: GroupIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return groups.create(db, ctx.user, body.name, body.currency, [m.model_dump() for m in body.members])


@router.get("/groups/{gid}")
def group_detail(gid: str, ctx: Auth, db: Db) -> dict[str, Any]:
    return groups.detail(db, ctx.uid, gid)


@router.post("/groups/{gid}/members", status_code=status.HTTP_201_CREATED)
def add_member(gid: str, body: MemberIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return groups.add_member(db, ctx.uid, gid, body.model_dump())


@router.post("/groups/{gid}/expenses", status_code=status.HTTP_201_CREATED)
def add_group_expense(gid: str, body: GroupExpenseIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return groups.add_expense(db, ctx.user, gid, body.model_dump())


@router.delete("/groups/{gid}/expenses/{eid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group_expense(gid: str, eid: str, ctx: Auth, db: Db) -> None:
    groups.delete_expense(db, ctx.uid, gid, eid)


@router.post("/groups/{gid}/settlements", status_code=status.HTTP_201_CREATED)
def settle(gid: str, body: SettleIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return groups.settle(db, ctx.uid, gid, body.from_member, body.to_member, body.amount_minor, body.date)


@router.post("/groups/{gid}/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave_group(gid: str, ctx: Auth, db: Db) -> None:
    groups.leave(db, ctx.uid, gid)


# --- Alert / e-mail imports ---------------------------------------------------------------------------

class AlertTextIn(Strict):
    wallet_id: str
    text: Annotated[str, StringConstraints(min_length=1, max_length=200_000)]
    dayfirst: bool = True


@router.post("/imports/alerts/preview")
def alerts_preview(body: AlertTextIn, ctx: Auth, db: Db) -> dict[str, Any]:
    rate_limit.enforce(f"import:user:{ctx.uid}", "30/3600")
    rows = alerts_import.rows_from_text(body.text, body.dayfirst)
    return imports.build_preview(db, ctx.user, body.wallet_id, rows)


@router.post("/imports/eml/preview")
async def eml_preview(ctx: Auth, db: Db, wallet_id: str = Form(...), files: list[UploadFile] = File(...)) -> dict[str, Any]:
    rate_limit.enforce(f"import:user:{ctx.uid}", "30/3600")
    if len(files) > 200:
        raise AppError("too_many_files", "Upload at most 200 e-mails at a time.", 422)
    loaded = [(f.filename or "mail.eml", await _read_upload(f)) for f in files]
    return imports.build_preview(db, ctx.user, wallet_id, alerts_import.rows_from_eml(loaded))


# --- Integrations status ---------------------------------------------------------------------------------

@router.get("/integrations")
def integrations(ctx: Auth) -> list[dict[str, Any]]:
    s = get_settings()
    ocr = receipts.ocr_status()
    ai = llm.status()
    return [
        {"key": "file_import", "name": "Bank statement import (CSV, Excel, PDF)", "status": "available", "cost": "free"},
        {"key": "alerts", "name": "Bank alert e-mails (.eml) and pasted SMS", "status": "available", "cost": "free",
         "note": "Upload saved e-mails or paste alert text. FINORA doesn't connect to your mailbox."},
        {"key": "receipt_pdf", "name": "PDF receipts and invoices", "status": "available", "cost": "free"},
        {"key": "receipt_ocr", "name": "Photo receipt OCR (Tesseract, on this server)", "status": "available" if ocr["images"] else "not_configured",
         "cost": "free", "note": ocr["reason"]},
        {"key": "fx", "name": "Reference exchange rates (ECB via Frankfurter)", "status": "available" if s.fx_provider_url else "disabled",
         "cost": "free", "note": "Daily reference rates; you can also enter your own."},
        {"key": "ai", "name": "External AI provider for copilot wording", "status": "available" if ai["available"] else "not_configured",
         "cost": "paid" if ai.get("paid") else ("varies" if ai.get("paid") is None else "free"), "note": ai.get("reason"),
         "provider": ai["provider"]},
        {"key": "gmail_sync", "name": "Automatic Gmail sync", "status": "not_implemented",
         "note": "Not built. Use .eml upload instead."},
        {"key": "account_aggregator", "name": "India Account Aggregator (bank data sharing)", "status": "not_available",
         "note": "Requires a licensed FIU partner. Not connected; FINORA never asks for bank passwords or OTPs."},
        {"key": "open_banking", "name": "Open banking (Plaid / TrueLayer / Salt Edge)", "status": "not_implemented",
         "note": "No live bank connections. Paid third-party services would be needed."},
        {"key": "payments", "name": "Payments and cancellations", "status": "not_supported",
         "note": "By design FINORA never moves money or cancels services."},
    ]


# --- Demo mode -----------------------------------------------------------------------------------------

@router.get("/demo")
def demo_status(ctx: Auth) -> dict[str, Any]:
    return {"is_demo": ctx.user.get("is_demo", False),
            "how_to_create": "An administrator can run `python -m app.cli seed-demo` to create a separate demo account with fictional data."}

