"""Receipt capture: store the original in the encrypted vault, extract text, parse a draft.

Text extraction:
  * PDF receipts/invoices with embedded text: pdfplumber (always available).
  * Images: local Tesseract OCR via ``pytesseract`` *if installed* (optional,
    free; not bundled). Without it, image uploads are stored and the user is
    told OCR is unavailable and can type or paste the receipt text instead.
No receipt is sent to an external service.
"""

from __future__ import annotations

import io
import re
import shutil
from datetime import date
from decimal import Decimal
from functools import lru_cache
from typing import Any

from pymongo.database import Database

from app.core.config import get_settings
from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import AppError
from app.core.money import Money, MoneyError
from app.db.mongo import new_id, utcnow
from app.services import vault
from app.services.categorize import Categorizer
from app.services.imports import parse_amount_text, parse_date_text
from app.services.users import base_currency

TOTAL_WORDS = re.compile(r"\b(grand\s*total|total\s*amount|amount\s*due|net\s*amount|net\s*payable|total\s*payable|bill\s*amount|total|amount\s*paid|balance\s*due)\b", re.I)
TAX_WORDS = re.compile(r"\b(cgst|sgst|igst|gst|vat|tax|service\s*charge|cess)\b", re.I)
SKIP_ITEM = re.compile(r"\b(sub\s*total|subtotal|total|tax|gst|vat|cgst|sgst|igst|change|cash|card|upi|tendered|balance|discount|round(?:ing)?\s*off|savings|invoice|bill\s*no|gstin|phone|tel|date|time|qty|rate|amount)\b", re.I)
AMOUNT_AT_END = re.compile(r"(-?\(?[₹$€£]?\s*\d{1,3}(?:[,\s]\d{2,3})*(?:\.\d{1,3})|-?\(?[₹$€£]?\s*\d+(?:\.\d{1,3})?)\)?\s*$")
DATE_IN_TEXT = re.compile(r"\b(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}[\s-](?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*[\s-]\d{2,4})\b", re.I)


@lru_cache
def ocr_status() -> dict[str, Any]:
    if get_settings().ocr_provider == "none":
        return {"images": False, "reason": "OCR is turned off (FINORA_OCR_PROVIDER=none)."}
    try:
        import pytesseract  # type: ignore[import-not-found]
    except ImportError:
        return {"images": False, "reason": "Install Tesseract OCR and `pip install pytesseract` to read photos of receipts."}
    if not shutil.which("tesseract") and not getattr(pytesseract.pytesseract, "tesseract_cmd", None):
        return {"images": False, "reason": "The Tesseract program isn't installed or isn't on PATH."}
    try:
        pytesseract.get_tesseract_version()
    except Exception:  # noqa: BLE001
        return {"images": False, "reason": "Tesseract is installed but could not be started."}
    return {"images": True, "reason": None}


def extract_text(content: bytes, content_type: str) -> tuple[str | None, str]:
    """Return (text, method). Text is None when it can't be extracted locally."""
    if content_type == "application/pdf":
        import pdfplumber

        with pdfplumber.open(io.BytesIO(content)) as pdf:
            text = "\n".join((page.extract_text() or "") for page in pdf.pages[:10])
        if text.strip():
            return text, "pdf_text"
        content_type = "image/scan"
    if content_type.startswith("image/"):
        status = ocr_status()
        if not status["images"]:
            return None, "unavailable"
        import pytesseract  # type: ignore[import-not-found]
        from PIL import Image, ImageOps

        if content_type == "image/scan":
            return None, "unavailable"  # scanned PDFs need rasterising; not supported without extra tools
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(content))).convert("L")
        if max(img.size) < 1400:
            scale = 1400 / max(img.size)
            img = img.resize((int(img.width * scale), int(img.height * scale)))
        return pytesseract.image_to_string(img), "tesseract"
    if content_type.startswith("text/"):
        return content.decode("utf-8", errors="replace"), "text"
    return None, "unsupported"


def _num(raw: str) -> Decimal | None:
    value = parse_amount_text(raw.replace(" ", ""))
    return abs(value) if value is not None else None


def parse_text(text: str, currency_hint: str = "INR") -> dict[str, Any]:
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in (text or "").splitlines()]
    lines = [ln for ln in lines if ln]
    merchant = None
    for ln in lines[:6]:
        letters = sum(ch.isalpha() for ch in ln)
        if letters >= 3 and letters / max(len(ln), 1) > 0.5 and not re.search(r"\b(tax invoice|invoice|receipt|bill|gstin|welcome)\b", ln, re.I):
            merchant = ln.title()[:80]
            break
    found_date = None
    for m in DATE_IN_TEXT.finditer(text or ""):
        d = parse_date_text(m.group(1).replace(".", "/"), dayfirst=True)
        if d and d <= date.today():
            found_date = d
            break
    total = None
    total_candidates = []
    tax = Decimal(0)
    items = []
    for ln in lines:
        m = AMOUNT_AT_END.search(ln)
        if not m:
            continue
        value = _num(m.group(1))
        if value is None:
            continue
        label = ln[: m.start()].strip(" :.-")
        if TOTAL_WORDS.search(label) and not re.search(r"sub\s*total", label, re.I):
            total_candidates.append(value)
        elif TAX_WORDS.search(label) and not SKIP_ITEM.search(label.replace("tax", "").replace("gst", "")):
            tax += value
        elif label and not SKIP_ITEM.search(label) and sum(ch.isalpha() for ch in label) >= 2:
            qty = 1.0
            qm = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:x|@|nos?|pcs?|qty)\b", label, re.I)
            if qm:
                qty = float(qm.group(1))
                label = (label[: qm.start()] + label[qm.end():]).strip()
            items.append({"name": label[:120], "quantity": qty, "amount": value})
    if total_candidates:
        total = max(total_candidates)
    elif items:
        total = sum((i["amount"] for i in items), Decimal(0)) + tax
    method = None
    low = (text or "").lower()
    for pattern, name in ((r"\bupi\b|gpay|phonepe|paytm", "upi"), (r"credit card|visa|mastercard|rupay|amex", "credit_card"),
                          (r"debit card", "debit_card"), (r"\bcash\b", "cash")):
        if re.search(pattern, low):
            method = name
            break
    currency = currency_hint
    for sym, code in (("₹", "INR"), ("$", "USD"), ("€", "EUR"), ("£", "GBP"), ("aed", "AED"), ("sar", "SAR")):
        if sym in low:
            currency = code
            break

    def minor(v: Decimal | None) -> int | None:
        if v is None:
            return None
        try:
            return Money.from_decimal(v, currency).minor
        except MoneyError:
            return None

    items_out = [{"name": i["name"], "quantity": i["quantity"], "amount_minor": minor(i["amount"]) or 0} for i in items[:200]]
    items_sum = sum(i["amount_minor"] for i in items_out)
    warnings = []
    total_minor = minor(total)
    if total_minor is None:
        warnings.append("Couldn't find the total. Please enter it.")
    elif items_out and abs(items_sum + (minor(tax) or 0) - total_minor) > max(total_minor // 50, 100):
        warnings.append("Item amounts don't add up to the total. Check the items before saving.")
    if not found_date:
        warnings.append("No date found. Today's date was used.")
    return {"merchant": merchant, "date": (found_date or date.today()).isoformat(), "total_minor": total_minor,
            "tax_minor": minor(tax) if tax else 0, "currency": currency, "payment_method": method, "items": items_out,
            "warnings": warnings}


def scan(db: Database, user: dict[str, Any], filename: str, content: bytes, text_override: str | None = None) -> dict[str, Any]:
    uid = user["_id"]
    doc = vault.store(db, uid, filename, content, kind="receipt")
    text, method = (text_override, "manual") if text_override else extract_text(content, doc["content_type"])
    parsed = parse_text(text or "", base_currency(user)) if text else None
    if parsed:
        cat = Categorizer(db, uid).suggest(" ".join([parsed["merchant"] or ""] + [i["name"] for i in parsed["items"][:5]]), "expense", parsed["merchant"])
        parsed["category_id"] = cat and cat["category_id"]
        parsed["category_name"] = cat and cat["name"]
    rid = new_id()
    db.receipts.insert_one({"_id": rid, "user_id": uid, "document_id": doc["_id"], "method": method,
                            "text": encrypt_str(text) if text else None, "parsed": parsed, "status": "draft",
                            "transaction_id": None, "created_at": utcnow()})
    return public(db.receipts.find_one({"_id": rid}), ocr_message=None if text else ocr_status().get("reason") or "No text could be read.")


def reparse(db: Database, user: dict[str, Any], rid: str, text: str) -> dict[str, Any]:
    r = get(db, user["_id"], rid)
    parsed = parse_text(text, base_currency(user))
    db.receipts.update_one({"_id": r["_id"]}, {"$set": {"text": encrypt_str(text), "parsed": parsed, "method": "manual"}})
    return public(get(db, user["_id"], rid))


def get(db: Database, uid: str, rid: str) -> dict[str, Any]:
    r = db.receipts.find_one({"_id": rid, "user_id": uid})
    if not r:
        raise AppError("not_found", "Receipt not found.", 404)
    return r


def public(r: dict[str, Any], ocr_message: str | None = None) -> dict[str, Any]:
    return {"id": r["_id"], "document_id": r.get("document_id"), "method": r.get("method"), "status": r["status"],
            "text": decrypt_str(r["text"]) if r.get("text") else None, "parsed": r.get("parsed"),
            "transaction_id": r.get("transaction_id"), "created_at": r["created_at"], "ocr_message": ocr_message}


def list_receipts(db: Database, uid: str) -> list[dict[str, Any]]:
    return [public(r) for r in db.receipts.find({"user_id": uid}).sort("created_at", -1).limit(200)]


def confirm(db: Database, user: dict[str, Any], rid: str, data: dict[str, Any], client: Any = None) -> dict[str, Any]:
    from app.services import ledger

    r = get(db, user["_id"], rid)
    if r["status"] == "confirmed" and r.get("transaction_id"):
        return ledger.serialize_transaction(ledger.get_transaction(db, user["_id"], r["transaction_id"]))
    payload = {"kind": "expense", **data, "attachments": [r["document_id"]] if r.get("document_id") else [],
               "idempotency_key": f"receipt:{rid}"}
    t = ledger.create_transaction(db, user, payload, source="receipt", client=client)
    db.receipts.update_one({"_id": rid}, {"$set": {"status": "confirmed", "transaction_id": t["_id"]}})
    if r.get("document_id"):
        db.documents.update_one({"_id": r["document_id"]}, {"$set": {"transaction_id": t["_id"]}})
    return ledger.serialize_transaction(t)
