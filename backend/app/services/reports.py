"""Reports: monthly / custom-range statements as PDF, CSV or Excel, plus a tax summary."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from typing import Any

from pymongo.database import Database

from app.core.crypto import decrypt_str
from app.core.money import Money
from app.services import txview
from app.services.users import base_currency, dec


def build(db: Database, user: dict[str, Any], start: str, end: str) -> dict[str, Any]:
    uid = user["_id"]
    cur = base_currency(user)
    flows = txview.load(db, uid, start, end)
    cats: dict[str, dict[str, int]] = defaultdict(lambda: {"spend": 0, "earn": 0, "count": 0})
    tax: dict[str, int] = defaultdict(int)
    for r in flows.rows:
        name = flows.category_name(flows.top_category(r["category_id"]))
        cats[name]["spend"] += r["spend"]
        cats[name]["earn"] += r["earn"]
        cats[name]["count"] += 1
        c = flows.categories.get(r["category_id"] or "")
        if c and c.get("tax_deductible") and r["spend"]:
            tax[c["name"]] += r["spend"]
    wallets = {w["_id"]: w["name"] for w in db.wallets.find({"user_id": uid})}
    txns = []
    for t in db.transactions.find({"user_id": uid, "date": {"$gte": start, "$lte": end}}).sort([("date", 1), ("time", 1)]):
        txns.append({
            "date": t["date"], "kind": t["kind"], "description": t.get("description") or "", "merchant": t.get("merchant") or "",
            "category": flows.category_name(t.get("category_id")) if t.get("category_id") else "",
            "wallet": wallets.get(t["wallet_id"], ""), "to_wallet": wallets.get(t.get("to_wallet_id") or "", ""),
            "amount": Money(t["amount_minor"], t["currency"]).to_decimal(), "currency": t["currency"],
            "base_amount": _base_amount(t, cur),
            "payment_method": t.get("payment_method") or "", "tags": ", ".join(t.get("tags") or []),
            "notes": decrypt_str(t["notes"]) if t.get("notes") else "",
        })
    return {"title": f"FINORA statement {start} to {end}", "owner": dec(user.get("full_name")) or user["email"], "currency": cur,
            "start": start, "end": end, "income_minor": flows.earn, "expense_minor": flows.spend, "net_minor": flows.earn - flows.spend,
            "categories": sorted(({"name": k, **v} for k, v in cats.items()), key=lambda x: -(x["spend"] + x["earn"])),
            "tax_deductible": [{"name": k, "amount_minor": v} for k, v in sorted(tax.items(), key=lambda kv: -kv[1])],
            "transactions": txns, "unconverted": flows.unconverted, "generated": date.today().isoformat()}


def _base_amount(t: dict[str, Any], cur: str) -> Any:
    minor = t["postings"][0].get("base_amount_minor")
    return Money(abs(minor), cur).to_decimal() if minor is not None else None


COLUMNS = ["date", "kind", "description", "merchant", "category", "wallet", "to_wallet", "amount", "currency", "base_amount",
           "payment_method", "tags", "notes"]


def to_csv(rep: dict[str, Any]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for t in rep["transactions"]:
        w.writerow([_safe_cell(t[c]) for c in COLUMNS])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def _safe_cell(v: Any) -> Any:
    """Prevent spreadsheet formula injection from user-entered text."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return "" if v is None else v


def to_xlsx(rep: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    cur = rep["currency"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append([rep["title"]])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["Prepared for", rep["owner"]])
    ws.append(["Currency", cur])
    for label, key in (("Income", "income_minor"), ("Spending", "expense_minor"), ("Net", "net_minor")):
        ws.append([label, float(Money(rep[key], cur).to_decimal())])
    ws.append([])
    ws.append(["Category", "Spending", "Income", "Transactions"])
    for c in rep["categories"]:
        ws.append([c["name"], float(Money(c["spend"], cur).to_decimal()), float(Money(c["earn"], cur).to_decimal()), c["count"]])
    tx = wb.create_sheet("Transactions")
    tx.append(COLUMNS)
    for c in tx[1]:
        c.font = Font(bold=True)
    for t in rep["transactions"]:
        tx.append([float(t[c]) if c in ("amount", "base_amount") and t[c] is not None else _safe_cell(t[c]) for c in COLUMNS])
    if rep["tax_deductible"]:
        tax = wb.create_sheet("Tax summary")
        tax.append(["Category (marked tax-deductible)", "Amount"])
        for r in rep["tax_deductible"]:
            tax.append([r["name"], float(Money(r["amount_minor"], cur).to_decimal())])
        tax.append([])
        tax.append(["Check eligibility with a tax professional; categories are your own labels."])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(rep: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    cur = rep["currency"]

    def m(v: int) -> str:
        # ReportLab's built-in fonts lack some currency symbols, so use the ISO code.
        return f"{Money(v, cur).format(with_symbol=False)} {cur}"

    styles = getSampleStyleSheet()
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=rep["title"], author="FINORA")
    style = TableStyle([("FONT", (0, 0), (-1, 0), "Helvetica-Bold"), ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.grey),
                        ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f5f4")])])
    story = [Paragraph(rep["title"], styles["Title"]), Paragraph(f"Prepared for {rep['owner']} on {rep['generated']}", styles["Normal"]),
             Spacer(1, 6 * mm)]
    summary = Table([["", "Amount"], ["Income", m(rep["income_minor"])], ["Spending", m(rep["expense_minor"])], ["Net", m(rep["net_minor"])]],
                    colWidths=[90 * mm, 60 * mm])
    summary.setStyle(style)
    story += [summary, Spacer(1, 6 * mm), Paragraph("By category", styles["Heading2"])]
    cat_rows = [["Category", "Spending", "Income", "Count"]] + [[c["name"], m(c["spend"]), m(c["earn"]), str(c["count"])] for c in rep["categories"]]
    ct = Table(cat_rows, colWidths=[70 * mm, 40 * mm, 40 * mm, 20 * mm])
    ct.setStyle(style)
    story += [ct]
    if rep["tax_deductible"]:
        story += [Spacer(1, 6 * mm), Paragraph("Tax-deductible categories (your labels)", styles["Heading2"])]
        tt = Table([["Category", "Amount"]] + [[r["name"], m(r["amount_minor"])] for r in rep["tax_deductible"]], colWidths=[90 * mm, 60 * mm])
        tt.setStyle(style)
        story += [tt]
    story += [Spacer(1, 6 * mm), Paragraph("Transactions", styles["Heading2"])]
    rows = [["Date", "Type", "Description", "Category", "Amount"]]
    for t in rep["transactions"][:1500]:
        desc = (t["description"] or t["merchant"])[:48]
        rows.append([t["date"], t["kind"], desc, t["category"][:22], f"{t['amount']} {t['currency']}"])
    tt = Table(rows, colWidths=[22 * mm, 18 * mm, 72 * mm, 36 * mm, 30 * mm], repeatRows=1)
    tt.setStyle(style)
    story += [tt]
    if len(rep["transactions"]) > 1500:
        story.append(Paragraph(f"Showing the first 1500 of {len(rep['transactions'])} transactions. Export CSV for all.", styles["Italic"]))
    if rep["unconverted"]:
        story.append(Paragraph(f"{rep['unconverted']} foreign-currency transactions had no exchange rate and are excluded from totals.", styles["Italic"]))
    doc.build(story)
    return out.getvalue()
