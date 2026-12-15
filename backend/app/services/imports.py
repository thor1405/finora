"""Statement and spreadsheet import: CSV, Excel (.xlsx) and text-based PDF statements.

Parsing never writes to the ledger. It returns a preview the user reviews; the
commit step creates transactions with deterministic idempotency keys, so
importing the same file twice cannot create duplicates.
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.core.money import Money, MoneyError
from app.db.mongo import new_id
from app.services import ledger
from app.services.categorize import Categorizer

DATE_FORMATS_DAYFIRST = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%d-%b-%y", "%d %b %y")
DATE_FORMATS_MONTHFIRST = ("%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y")
DATE_FORMATS_ISO = ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S")

HEADER_ALIASES = {
    "date": ("date", "txn date", "transaction date", "value date", "posting date", "tran date", "booking date"),
    "description": ("description", "narration", "details", "particulars", "remarks", "transaction details", "merchant", "payee", "memo"),
    "amount": ("amount", "transaction amount", "amt", "value"),
    "debit": ("debit", "withdrawal", "withdrawal amt", "withdrawal amount", "dr", "debit amount", "money out", "paid out"),
    "credit": ("credit", "deposit", "deposit amt", "deposit amount", "cr", "credit amount", "money in", "paid in"),
    "type": ("type", "dr/cr", "cr/dr", "transaction type", "debit/credit"),
    "category": ("category",),
    "balance": ("balance", "closing balance", "running balance"),
}


def parse_date_text(raw: str, dayfirst: bool = True) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    formats = DATE_FORMATS_ISO + (DATE_FORMATS_DAYFIRST + DATE_FORMATS_MONTHFIRST if dayfirst else DATE_FORMATS_MONTHFIRST + DATE_FORMATS_DAYFIRST)
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def parse_amount_text(raw: Any) -> Decimal | None:
    """'₹1,234.50' → 1234.50 · '(500)' → -500 · '500 Dr' → -500 · '500 Cr' → 500."""
    if raw is None:
        return None
    if isinstance(raw, (int, float, Decimal)):
        return Decimal(str(raw))
    text = str(raw).strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")") or text.startswith("-")
    upper = text.upper()
    if re.search(r"\bDR\b|\bDEBIT\b", upper):
        negative = True
    cleaned = re.sub(r"[^0-9.]", "", text.replace(",", ""))
    if not cleaned or cleaned.count(".") > 1:
        return None
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return -value if negative else value


def _map_headers(headers: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    norm = [re.sub(r"[^a-z/ ]", "", (h or "").lower()).strip() for h in headers]
    for field, aliases in HEADER_ALIASES.items():
        for i, h in enumerate(norm):
            if h in aliases and i not in mapping.values():
                mapping[field] = i
                break
    if "date" not in mapping or not ({"amount"} & mapping.keys() or {"debit", "credit"} & mapping.keys()):
        raise AppError("unrecognised_columns",
                       "Couldn't find date and amount columns. Expected headers like Date, Description, Amount (or Debit/Credit).", 422)
    return mapping


def _rows_from_table(table: list[list[Any]], dayfirst: bool) -> list[dict[str, Any]]:
    # Find the header row (first row that maps successfully, within the first 15 rows).
    header_idx, mapping = None, None
    for i, row in enumerate(table[:15]):
        try:
            mapping = _map_headers([str(c or "") for c in row])
            header_idx = i
            break
        except AppError:
            continue
    if mapping is None or header_idx is None:
        raise AppError("unrecognised_columns",
                       "Couldn't find date and amount columns. Expected headers like Date, Description, Amount (or Debit/Credit).", 422)
    out = []
    for n, row in enumerate(table[header_idx + 1:], start=header_idx + 2):
        cells = list(row) + [None] * 10

        def cell(field: str, cells: list[Any] = cells) -> Any:
            return cells[mapping[field]] if field in mapping else None

        raw_date = cell("date")
        d = raw_date.date() if isinstance(raw_date, datetime) else raw_date if isinstance(raw_date, date) else parse_date_text(str(raw_date or ""), dayfirst)
        desc = str(cell("description") or "").strip()
        amount: Decimal | None
        if "debit" in mapping or "credit" in mapping:
            debit, credit = parse_amount_text(cell("debit")), parse_amount_text(cell("credit"))
            amount = (abs(credit) if credit else Decimal(0)) - (abs(debit) if debit else Decimal(0)) if (debit or credit) else None
        else:
            amount = parse_amount_text(cell("amount"))
            t = str(cell("type") or "").strip().lower()
            if amount is not None and t in ("dr", "debit", "d", "withdrawal", "expense"):
                amount = -abs(amount)
            elif amount is not None and t in ("cr", "credit", "c", "deposit", "income"):
                amount = abs(amount)
        if d is None and amount is None and not desc:
            continue  # blank / footer row
        out.append({"row": n, "date": d, "description": desc, "amount": amount,
                    "category_hint": str(cell("category") or "").strip() or None})
    return out


def parse_file(filename: str, content: bytes, dayfirst: bool = True) -> list[dict[str, Any]]:
    name = filename.lower()
    if name.endswith(".csv") or name.endswith(".txt"):
        text = content.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        return _rows_from_table(list(csv.reader(io.StringIO(text), dialect)), dayfirst)
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001 - any parse failure is a user-facing format error
            raise AppError("invalid_file", "That Excel file couldn't be read.", 422) from exc
        ws = wb.worksheets[0]
        return _rows_from_table([list(r) for r in ws.iter_rows(values_only=True)], dayfirst)
    if name.endswith(".pdf"):
        return _parse_pdf(content, dayfirst)
    raise AppError("unsupported_file", "Upload a CSV, Excel (.xlsx) or text-based PDF statement.", 415)


_PDF_LINE = re.compile(
    r"^(?P<date>\d{1,2}[/\-. ](?:\d{1,2}|[A-Za-z]{3})[/\-. ]\d{2,4})\s+(?P<desc>.+?)\s+(?P<amount>[-(]?[\d,]+\.\d{2}\)?)\s*(?P<drcr>Dr|Cr|DR|CR)?\b"
)


def _parse_pdf(content: bytes, dayfirst: bool) -> list[dict[str, Any]]:
    import pdfplumber

    try:
        pdf = pdfplumber.open(io.BytesIO(content))
    except Exception as exc:  # noqa: BLE001
        raise AppError("invalid_file", "That PDF couldn't be opened.", 422) from exc
    with pdf:
        table: list[list[Any]] = []
        lines: list[str] = []
        for page in pdf.pages[:50]:
            for t in page.extract_tables() or []:
                table.extend(t)
            lines.extend((page.extract_text() or "").splitlines())
    if table:
        try:
            return _rows_from_table(table, dayfirst)
        except AppError:
            pass
    rows = []
    for i, line in enumerate(lines, start=1):
        m = _PDF_LINE.match(line.strip())
        if not m:
            continue
        amount = parse_amount_text(m["amount"])
        if amount is not None and m["drcr"]:
            amount = -abs(amount) if m["drcr"].lower() == "dr" else abs(amount)
        rows.append({"row": i, "date": parse_date_text(m["date"], dayfirst), "description": m["desc"].strip(),
                     "amount": amount, "category_hint": None})
    if not rows:
        raise AppError("unsupported_pdf",
                       "No transactions found. Only text-based PDF statements are supported (not scanned images).", 422)
    return rows


def build_preview(db: Database, user: dict[str, Any], wallet_id: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    wallet = ledger.get_wallet(db, user["_id"], wallet_id)
    cat = Categorizer(db, user["_id"])
    occurrences: Counter[str] = Counter()
    preview = []
    for r in rows:
        errors = []
        if r["date"] is None:
            errors.append("Unreadable date")
        if r["amount"] is None or r["amount"] == 0:
            errors.append("Missing amount")
        kind = "income" if (r["amount"] or 0) > 0 else "expense"
        amount_minor = None
        if r["amount"] is not None and r["amount"] != 0:
            try:
                amount_minor = Money.from_decimal(abs(r["amount"]), wallet["currency"]).minor
            except MoneyError:
                errors.append(f"Amount has too many decimals for {wallet['currency']}")
        day = r["date"].isoformat() if r["date"] else None
        item: dict[str, Any] = {"row": r["row"], "date": day, "description": r["description"][:300], "kind": kind,
                                "amount_minor": amount_minor, "currency": wallet["currency"], "errors": errors}
        if not errors:
            fp = ledger.fingerprint(wallet_id, kind, amount_minor, day, r["description"])
            occurrences[fp] += 1
            item["idempotency_key"] = f"import:{wallet_id}:{fp}:{occurrences[fp]}"
            item["already_imported"] = db.transactions.count_documents(
                {"user_id": user["_id"], "idempotency_key": item["idempotency_key"]}, limit=1) > 0
            built = {"kind": kind, "amount_minor": amount_minor, "wallet_id": wallet_id, "date": day,
                     "merchant_key": ledger.normalize_merchant(r["description"]), "fingerprint": fp}
            item["possible_duplicate"] = not item["already_imported"] and bool(ledger.find_possible_duplicates(db, user["_id"], built))
            hint = r.get("category_hint")
            hinted = cat.by_name.get(hint.lower()) if hint else None
            sug = ({"category_id": hinted["_id"], "name": hinted["name"], "confidence": 1.0, "reason": "From file"}
                   if hinted and hinted["kind"] == kind else cat.suggest(r["description"], kind))
            item["category_id"] = sug["category_id"] if sug else None
            item["category_name"] = sug["name"] if sug else None
        preview.append(item)
    valid = [p for p in preview if not p["errors"]]
    return {"wallet_id": wallet_id, "rows": preview, "summary": {
        "total_rows": len(preview), "valid": len(valid), "errors": len(preview) - len(valid),
        "already_imported": sum(1 for p in valid if p.get("already_imported")),
        "possible_duplicates": sum(1 for p in valid if p.get("possible_duplicate")),
    }}


def commit(db: Database, user: dict[str, Any], wallet_id: str, rows: list[dict[str, Any]], client: Any = None) -> dict[str, Any]:
    batch = new_id()
    items, skipped = [], 0
    for r in rows:
        if db.transactions.count_documents({"user_id": user["_id"], "idempotency_key": r["idempotency_key"]}, limit=1):
            skipped += 1
            continue
        items.append({"kind": r["kind"], "amount_minor": r["amount_minor"], "date": r["date"], "wallet_id": wallet_id,
                      "description": r.get("description"), "merchant": r.get("merchant") or r.get("description"),
                      "category_id": r.get("category_id"), "idempotency_key": r["idempotency_key"],
                      "import_batch_id": batch, "tags": ["imported"]})
    created = ledger.create_bulk(db, user, items, source="import", client=client)
    return {"batch_id": batch, "created": len(created), "skipped_existing": skipped}
