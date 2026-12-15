"""Import from bank alert e-mails (.eml) and pasted SMS / alert text.

Works on files or text the user provides. FINORA never asks for e-mail or bank
passwords, OTPs or PINs, and does not connect to a mailbox. Recognised alerts
become rows in the normal import preview, so nothing is saved until the user
confirms.
"""

from __future__ import annotations

import email
import html
import re
from decimal import Decimal
from email import policy
from typing import Any

from app.core.errors import AppError
from app.services.imports import parse_amount_text, parse_date_text

_AMT = r"(?:INR|Rs\.?|₹|USD|\$|AED|EUR|€|GBP|£)\s?([\d,]+(?:\.\d{1,3})?)"
DEBIT = re.compile(r"\b(debited|spent|paid|withdrawn|sent|purchase|charged|dr\.?)\b", re.I)
CREDIT = re.compile(r"\b(credited|received|deposited|refund(?:ed)?|cr\.?)\b", re.I)
DATE = re.compile(r"\b(\d{1,2}[-/.](?:\d{1,2}|[A-Za-z]{3})[-/.]\d{2,4}|\d{4}-\d{2}-\d{2})\b")
MERCHANT = re.compile(r"\b(?:at|to|towards|info:?|VPA|from|by)\s+([A-Za-z0-9@._&' -]{3,40}?)(?=\s+(?:on|ref|via|avl|avail|upi|txn|\.|,)|[.,;]|$)", re.I)
NOT_TXN = re.compile(r"\b(otp|one time password|will be debited|due on|minimum due|statement is ready|offer|pre-?approved|mandate.*registered)\b", re.I)


def _body_from_eml(content: bytes) -> str:
    msg = email.message_from_bytes(content, policy=policy.default)
    parts = []
    subject = msg.get("subject") or ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = part.get_content_type()
        if part.get_content_disposition() == "attachment":
            continue
        try:
            payload = part.get_content()
        except (LookupError, KeyError):
            continue
        if not isinstance(payload, str):
            continue
        if ctype == "text/plain":
            parts.append(payload)
        elif ctype == "text/html" and not parts:
            text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", payload, flags=re.S | re.I)
            parts.append(html.unescape(re.sub(r"<[^>]+>", " ", text)))
    return subject + "\n" + "\n".join(parts)


def parse_alert(text: str, dayfirst: bool = True) -> dict[str, Any] | None:
    flat = re.sub(r"\s+", " ", text).strip()
    if NOT_TXN.search(flat):
        return None
    m = re.search(_AMT, flat, re.I)
    if not m:
        return None
    amount = parse_amount_text(m.group(1))
    if amount is None or amount == 0:
        return None
    d, c = DEBIT.search(flat), CREDIT.search(flat)
    if not d and not c:
        return None
    is_credit = bool(c) and (not d or c.start() < d.start())
    dm = DATE.search(flat)
    day = parse_date_text(dm.group(1).replace(".", "/"), dayfirst) if dm else None
    mm = MERCHANT.search(flat[m.end():]) or MERCHANT.search(flat)
    merchant = mm.group(1).strip(" .-") if mm else None
    if merchant and re.fullmatch(r"(a/?c|account|your|xx\d+|card|\*+\d+).*", merchant, re.I):
        merchant = None
    desc = merchant or ("Credit" if is_credit else "Debit")
    return {"date": day, "description": desc[:120], "amount": abs(Decimal(amount)) * (1 if is_credit else -1), "category_hint": None}


def rows_from_text(text: str, dayfirst: bool = True) -> list[dict[str, Any]]:
    chunks = [c for c in re.split(r"\n\s*\n|\n(?=\S)", text) if c.strip()]
    rows = []
    for i, chunk in enumerate(chunks[:2000], start=1):
        r = parse_alert(chunk, dayfirst)
        if r:
            rows.append({"row": i, **r})
    return rows


def rows_from_eml(files: list[tuple[str, bytes]], dayfirst: bool = True) -> list[dict[str, Any]]:
    rows = []
    for i, (name, content) in enumerate(files, start=1):
        if not name.lower().endswith(".eml"):
            raise AppError("unsupported_file", "Upload .eml files (save the e-mail from your mail app).", 415)
        r = parse_alert(_body_from_eml(content), dayfirst)
        if r:
            rows.append({"row": i, **r})
    return rows
