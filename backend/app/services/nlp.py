"""Natural-language transaction parser (voice and quick-add), rule-based and local.

Understands English with common Hindi/Hinglish words, several transactions per
sentence, shorthand amounts (1.5k, 2 lakh, ek hazaar), relative dates, payment
methods, merchants and categories. Nothing is sent to an external service. The
result is always a *draft*: the user confirms before anything is saved, and
anything uncertain comes back as a clarification question.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from pymongo.database import Database

from app.core.money import Money, MoneyError
from app.services.categorize import Categorizer
from app.services.users import base_currency

NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9,
    "das": 10, "bees": 20, "tees": 30, "chalis": 40, "pachas": 50, "pachaas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
    "a": 1, "an": 1, "half": 0.5, "dedh": 1.5, "dhai": 2.5,
}
MULTIPLIERS = {
    "hundred": 100, "sau": 100, "thousand": 1_000, "k": 1_000, "hazaar": 1_000, "hazar": 1_000, "grand": 1_000,
    "lakh": 100_000, "lac": 100_000, "lakhs": 100_000, "lacs": 100_000, "l": 100_000,
    "crore": 10_000_000, "cr": 10_000_000, "crores": 10_000_000, "million": 1_000_000, "m": 1_000_000, "mn": 1_000_000,
}
CURRENCY_HINTS = {
    "₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR", "rupee": "INR", "rupees": "INR", "rupaye": "INR", "rupay": "INR", "rupaiye": "INR",
    "$": "USD", "usd": "USD", "dollar": "USD", "dollars": "USD", "bucks": "USD", "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "£": "GBP", "gbp": "GBP", "pound": "GBP", "pounds": "GBP", "aed": "AED", "dirham": "AED", "dirhams": "AED", "dhs": "AED",
    "sar": "SAR", "riyal": "SAR", "riyals": "SAR", "¥": "JPY", "yen": "JPY", "sgd": "SGD", "kwd": "KWD", "dinar": "KWD",
}
PAYMENT_WORDS = [
    (r"credit\s*card", "credit_card"), (r"debit\s*card", "debit_card"), (r"\bcard\b", "debit_card"),
    (r"\b(upi|gpay|google\s*pay|phonepe|phone\s*pe|paytm|bhim)\b", "upi"), (r"\b(cash|nakad|naqad)\b", "cash"),
    (r"net\s*banking|neft|imps|rtgs", "net_banking"), (r"\bcheque|check\b", "cheque"), (r"\bwallet\b", "wallet"),
]
INCOME_WORDS = r"\b(received|receive|got|get|earned|earn|salary|credited|income|bonus|refund(?:ed)?|cashback|mila|mile|mili|aaya|aayi|aaye|kamaya|paid me|gave me|sold)\b"
EXPENSE_WORDS = r"\b(spent|spend|paid|pay|bought|buy|purchased|ordered|gave|kharch(?:a|e|ed)?|diya|diye|di|liya|liye|lia|kharida|bill|recharge|booked)\b"
TRANSFER_WORDS = r"\b(transfer(?:red)?|moved|move|withdrew|withdraw|withdrawn|deposited|deposit|topped up|top ?up|nikala|nikale)\b"
FILLER = (r"\b(i|me|my|mine|we|on|for|of|the|a|an|to|at|from|in|with|via|using|by|and|just|today|yesterday|aaj|kal|parso|"
          r"rupees?|rupaye|rupay|rs|inr|bucks|dollars?|ke|ki|ka|ko|se|par|mein|me|maine|mujhe|hai|tha|thi|was|is|some|around|about|"
          r"approx|almost|worth|total|spent|spend|paid|pay|bought|buy|got|received|earned|diya|diye|liya|kharcha|kharche|mila|aaya|via|"
          r"through|this|that|morning|evening|night|afternoon|ago|days?|last|week)\b")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
QUERY_WORDS = r"^(how much|how many|what|what's|whats|show|kitna|kitne|did i|do i|am i|can i|where|which|when|list|tell me)\b"

_NUM = r"\d+(?:[.,]\d+)*"
_AMOUNT = re.compile(
    rf"(?P<cur1>₹|\$|€|£|¥|\brs\.?|\binr\b|\busd\b|\baed\b|\beur\b|\bgbp\b|\bsar\b|\bsgd\b|\bkwd\b)?\s*"
    rf"(?P<num>{_NUM})\s*(?P<mult>k|thousand|hazaa?r|lakhs?|lacs?|crores?|cr|million|mn|m|grand|hundred|sau)?\b\.?\s*"
    rf"(?P<cur2>rupees?|rupaye|rupaiye|rupay|rs\.?|inr|dollars?|bucks|usd|euros?|eur|pounds?|gbp|aed|dirhams?|dhs|riyals?|sar|yen|sgd|kwd|dinars?)?\b",
    re.I,
)
_WORD_AMOUNT = re.compile(
    r"\b((?:(?:" + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)) + r")\s+)?(?:"
    + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)) + r")\s+(?:hundred|sau|thousand|hazaa?r|lakhs?|lacs?|crores?|million)"
    r"(?:\s+(?:and\s+)?(?:" + "|".join(sorted([w for w in NUMBER_WORDS if len(w) > 2] + ["hundred", "sau"], key=len, reverse=True)) + r"))*)\b",
    re.I,
)


@dataclass
class Draft:
    text: str
    kind: str = "expense"
    amount: Decimal | None = None
    currency: str | None = None
    date: date | None = None
    time: str | None = None
    payment_method: str | None = None
    merchant: str | None = None
    description: str = ""
    to_wallet_hint: str | None = None
    from_wallet_hint: str | None = None
    tags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _words_to_number(phrase: str) -> Decimal | None:
    total, current = Decimal(0), Decimal(0)
    seen = False
    for w in re.split(r"[\s-]+", phrase.lower()):
        if w in ("and", ""):
            continue
        if w in NUMBER_WORDS:
            current += Decimal(str(NUMBER_WORDS[w]))
            seen = True
        elif w in MULTIPLIERS:
            mult = Decimal(MULTIPLIERS[w])
            if mult == 100:
                current = (current or 1) * mult
            else:
                total += (current or 1) * mult
                current = Decimal(0)
            seen = True
        else:
            return None
    return total + current if seen else None


def _parse_number(num: str, mult: str | None) -> Decimal | None:
    raw = num
    if "," in raw and "." in raw:
        raw = raw.replace(",", "")
    elif "," in raw:
        parts = raw.split(",")
        # "1,500" / "1,50,000" are thousands separators; "12,5" is a decimal comma
        raw = raw.replace(",", "") if all(len(p) in (2, 3) for p in parts[1:]) else raw.replace(",", ".")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    if mult:
        key = mult.lower().rstrip(".")
        key = "hazaar" if key.startswith("haza") else key
        value *= MULTIPLIERS.get(key, 1)
    return value


def _strip_dates(text: str, today: date) -> tuple[str, date | None, str | None]:
    """Remove date/time expressions; return the cleaned text, date and HH:MM time."""
    t = f" {text} "
    found: date | None = None
    tm: str | None = None

    def take(pattern: str, fn: Any) -> None:
        nonlocal t, found
        m = re.search(pattern, t, re.I)
        if m and found is None:
            found = fn(m)
            t = t[: m.start()] + " " + t[m.end():]

    take(r"\b(day before yesterday|parso|parson)\b", lambda m: today - timedelta(days=2))
    take(r"\b(\d{1,2}|a|one|two|three|four|five|six|seven|ten)\s+(days?|weeks?)\s+(ago|back|pehle)\b",
         lambda m: today - timedelta(days=(int(m.group(1)) if m.group(1).isdigit() else {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4,
                                                                                         "five": 5, "six": 6, "seven": 7, "ten": 10}[m.group(1).lower()])
                                     * (7 if m.group(2).lower().startswith("week") else 1)))
    take(r"\b(yesterday|kal|last night)\b", lambda m: today - timedelta(days=1))
    take(r"\b(today|aaj|tonight|this morning|this evening|this afternoon)\b", lambda m: today)

    def weekday(m: re.Match) -> date:
        target = WEEKDAYS.index(m.group(2).lower())
        delta = (today.weekday() - target) % 7 or 7
        return today - timedelta(days=delta)

    take(r"\b(on|last|this past)?\s*(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", weekday)

    def dated(m: re.Match) -> date | None:
        day = int(m.group("d"))
        mon = MONTHS.get(m.group("m")[:3].lower()) if m.group("m") else today.month
        year = int(m.group("y")) if m.group("y") else today.year
        year = year + 2000 if year < 100 else year
        try:
            d = date(year, mon, day)
        except ValueError:
            return None
        if not m.group("y") and d > today + timedelta(days=1):
            d = d.replace(year=d.year - 1) if m.group("m") else (d.replace(month=12, year=d.year - 1) if mon == 1 else d.replace(month=mon - 1))
        return d

    take(r"\bon\s+(?:the\s+)?(?P<d>\d{1,2})(?:st|nd|rd|th)?(?:\s+(?:of\s+)?(?P<m>jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*))?(?:\s+(?P<y>\d{2,4}))?\b", dated)
    take(r"\b(?P<d>\d{1,2})(?:st|nd|rd|th)?\s+(?P<m>jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)(?:\s+(?P<y>\d{4}))?\b", dated)
    take(r"\b(?P<d>\d{1,2})/(?P<mm>\d{1,2})(?:/(?P<y>\d{2,4}))?\b",
         lambda m: _slash(m, today))

    m = re.search(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)\b", t, re.I)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3).lower() == "pm" and h < 12:
            h += 12
        if m.group(3).lower() == "am" and h == 12:
            h = 0
        if 0 <= h < 24 and 0 <= mi < 60:
            tm = f"{h:02d}:{mi:02d}"
            t = t[: m.start()] + " " + t[m.end():]
    else:
        m = re.search(r"\bat\s+([01]?\d|2[0-3]):([0-5]\d)\b", t)
        if m:
            tm = f"{int(m.group(1)):02d}:{m.group(2)}"
            t = t[: m.start()] + " " + t[m.end():]
    return t, found, tm


def _slash(m: re.Match, today: date) -> date | None:
    day, mon = int(m.group("d")), int(m.group("mm"))
    year = int(m.group("y")) if m.group("y") else today.year
    year = year + 2000 if year < 100 else year
    try:
        d = date(year, mon, day)
    except ValueError:
        return None
    if not m.group("y") and d > today + timedelta(days=1):
        d = d.replace(year=d.year - 1)
    return d


def _segments(text: str) -> list[str]:
    """Split a sentence into one segment per transaction (each must carry its own amount)."""
    parts = re.split(r"\s*(?:(?<!\d),|,(?!\d)|;|\band then\b|\bthen\b|\band also\b|\balso\b|\band\b|\baur\b|\bplus\b|&)\s*", text, flags=re.I)
    merged: list[str] = []
    for p in parts:
        if not p.strip():
            continue
        if merged and not _has_amount(p):
            merged[-1] = f"{merged[-1]} and {p}"
        elif merged and not _has_amount(merged[-1]):
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged or [text]


def _has_amount(text: str) -> bool:
    cleaned, _, _ = _strip_dates(text, date.today())
    return bool(re.search(r"\d", cleaned) or _WORD_AMOUNT.search(cleaned) or re.search(
        r"\b(" + "|".join(k for k in NUMBER_WORDS if len(k) > 2) + r")\s+(rupees?|rupaye|bucks|dollars?)\b", cleaned, re.I))


def parse_segment(text: str, today: date, carry: Draft | None = None) -> Draft:
    d = Draft(text=text.strip())
    t, d.date, d.time = _strip_dates(text, today)
    low = t.lower()

    if re.search(TRANSFER_WORDS, low) or re.search(r"\bfrom\s+(?:my\s+)?\w+\s+(?:account\s+)?to\s+(?:my\s+)?(cash|savings?|wallet|bank|card)\b", low):
        d.kind = "transfer"
        m = re.search(r"\bfrom\s+(?:my\s+)?([a-z][\w ]{1,30}?)\s+(?:account\s+)?(?:to|into|in)\s+(?:my\s+)?([a-z][\w ]{1,30}?)(?:\s+(?:account|wallet))?\s*$", low.strip())
        if m:
            d.from_wallet_hint, d.to_wallet_hint = m.group(1).strip(), m.group(2).strip()
        elif re.search(r"\b(withdrew|withdraw|withdrawn|nikala|nikale|atm)\b", low):
            d.from_wallet_hint, d.to_wallet_hint = "bank", "cash"
        elif re.search(r"\b(deposited|deposit)\b", low):
            d.from_wallet_hint, d.to_wallet_hint = "cash", "bank"
    elif re.search(INCOME_WORDS, low) and not re.search(r"\b(paid|spent|bought|kharch)\b", low):
        d.kind = "income"
    elif carry is not None and not re.search(EXPENSE_WORDS, low) and carry.kind in ("income", "expense"):
        d.kind = carry.kind

    for pattern, method in PAYMENT_WORDS:
        if re.search(pattern, low, re.I):
            d.payment_method = method
            break

    for w in ("lent", "udhaar", "udhar", "borrowed"):
        if re.search(rf"\b{w}\b", low):
            d.tags.append("lent" if w != "borrowed" else "borrowed")
            d.notes.append("Recorded as a normal transaction; add it to Shared or Debts if you want to track repayment.")

    m = _AMOUNT.search(t)
    while m and not m.group("num"):
        m = _AMOUNT.search(t, m.end() + 1)
    if m:
        d.amount = _parse_number(m.group("num"), m.group("mult"))
        cur = (m.group("cur1") or m.group("cur2") or "").lower().rstrip(".")
        d.currency = CURRENCY_HINTS.get(cur) or CURRENCY_HINTS.get(cur + "s") or (CURRENCY_HINTS.get(cur.rstrip("s")) if cur else None)
        t = t[: m.start()] + " " + t[m.end():]
    else:
        wm = _WORD_AMOUNT.search(t)
        if wm:
            d.amount = _words_to_number(wm.group(1))
            t = t[: wm.start()] + " " + t[wm.end():]
        else:
            wm = re.search(r"\b(" + "|".join(sorted((k for k in NUMBER_WORDS if len(k) > 2), key=len, reverse=True)) + r")\s+(rupees?|rupaye|bucks|dollars?)\b", t, re.I)
            if wm:
                d.amount = Decimal(str(NUMBER_WORDS[wm.group(1).lower()]))
                d.currency = CURRENCY_HINTS.get(wm.group(2).lower())
                t = t[: wm.start()] + " " + t[wm.end():]
    curm = re.search(r"\b(rupees?|rupaye|dollars?|bucks|euros?|pounds?|dirhams?|riyals?)\b", t, re.I)
    if curm and not d.currency:
        d.currency = CURRENCY_HINTS.get(curm.group(1).lower())

    mm = re.search(r"\b(?:at|from|to|with|on|@)\s+([A-Z][\w&'.-]*(?:\s+[A-Z][\w&'.-]*){0,3})", t)
    if not mm:
        mm = re.search(r"\b(?:at|from|@)\s+([a-z][\w&'.-]+(?:\s+[a-z][\w&'.-]+)?)\s*$", t.strip(), re.I)
    if mm and d.kind != "transfer":
        cand = mm.group(1).strip(" .")
        if cand.lower() not in ("my", "the", "cash", "upi", "card", "home", "work", "office", "bank", "account"):
            d.merchant = " ".join(w if w[:1].isupper() else w.capitalize() for w in cand.split())

    desc = t
    if d.merchant and mm:
        desc = desc.replace(mm.group(0), " ")
    for pattern, _ in PAYMENT_WORDS:
        desc = re.sub(pattern, " ", desc, flags=re.I)
    desc = re.sub(INCOME_WORDS, " ", desc, flags=re.I)
    desc = re.sub(EXPENSE_WORDS, " ", desc, flags=re.I)
    desc = re.sub(TRANSFER_WORDS, " ", desc, flags=re.I)
    desc = re.sub(FILLER, " ", desc, flags=re.I)
    desc = re.sub(r"[^\w&'.\- ]", " ", desc)
    desc = re.sub(r"\s+", " ", desc).strip(" .-")
    d.description = (desc[:1].upper() + desc[1:]) if desc else (d.merchant or "")
    if d.kind == "income" and re.search(r"\bsalary\b", low) and "salary" not in d.description.lower():
        d.description = ("Salary " + d.description).strip()
    return d


def _pick_wallet(wallets: list[dict[str, Any]], method: str | None, hint: str | None, default_id: str | None) -> tuple[str | None, bool]:
    """Return (wallet_id, ambiguous)."""
    active = [w for w in wallets if not w.get("archived")]
    if not active:
        return None, True
    if hint:
        h = hint.lower()
        named = [w for w in active if h in w["name"].lower()]
        if len(named) == 1:
            return named[0]["_id"], False
        kind_map = {"cash": "cash", "bank": "bank", "savings": "savings", "saving": "savings", "card": "credit_card", "wallet": "digital_wallet"}
        kinds = [w for w in active if w["kind"] == kind_map.get(h.split()[0], h)]
        if len(kinds) == 1:
            return kinds[0]["_id"], False
    if method:
        wanted = {"cash": ("cash",), "upi": ("upi", "bank", "savings"), "debit_card": ("debit_card", "bank", "savings"),
                  "credit_card": ("credit_card",), "net_banking": ("bank", "savings"), "wallet": ("digital_wallet",),
                  "cheque": ("bank",)}.get(method, ())
        for kind in wanted:
            matches = [w for w in active if w["kind"] == kind]
            if len(matches) == 1:
                return matches[0]["_id"], False
            if matches:
                return (default_id if default_id in [w["_id"] for w in matches] else matches[0]["_id"]), True
    if default_id and any(w["_id"] == default_id for w in active):
        return default_id, False
    if len(active) == 1:
        return active[0]["_id"], False
    return active[0]["_id"], True


def parse(db: Database, user: dict[str, Any], text: str, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    text = (text or "").strip()[:1000]
    if not text:
        return {"intent": "empty", "transactions": [], "clarifications": ["I didn't catch anything. Try “Spent 250 on lunch with UPI”."]}
    if re.search(QUERY_WORDS, text.lower()) and not re.search(r"\b(spent|paid|bought|received|got)\s+\d", text.lower()):
        return {"intent": "query", "question": text, "transactions": [], "clarifications": []}
    uid = user["_id"]
    base = base_currency(user)
    wallets = list(db.wallets.find({"user_id": uid, "archived": {"$ne": True}}))
    default_wallet = (user.get("preferences") or {}).get("default_wallet_id")
    cat = Categorizer(db, uid)
    out, clar, prev = [], [], None
    for i, seg in enumerate(_segments(text)):
        d = parse_segment(seg, today, prev)
        prev = d
        if d.date is None:
            d.date = next((o["_date"] for o in reversed(out) if o.get("_date")), None) or today
        currency = d.currency or base
        needs: list[str] = []
        amount_minor = None
        if d.amount is None or d.amount <= 0:
            needs.append("amount")
            clar.append(f"How much was “{d.description or seg}”?")
        else:
            try:
                amount_minor = Money.from_decimal(d.amount, currency).minor
            except MoneyError:
                amount_minor = Money.from_decimal(d.amount.quantize(Decimal(1)), currency).minor
        item: dict[str, Any] = {
            "index": i, "source_text": seg.strip(), "kind": d.kind, "amount_minor": amount_minor, "currency": currency,
            "date": d.date.isoformat(), "time": d.time, "description": d.description[:300], "merchant": d.merchant,
            "payment_method": d.payment_method, "tags": d.tags, "notes": d.notes, "needs": needs, "_date": d.date,
        }
        if d.kind == "transfer":
            src, amb1 = _pick_wallet(wallets, None, d.from_wallet_hint, None)
            dst, amb2 = _pick_wallet([w for w in wallets if w["_id"] != src], None, d.to_wallet_hint, None)
            item.update({"wallet_id": src, "to_wallet_id": dst, "category_id": None, "category_name": None})
            if amb1 or amb2 or not dst:
                needs.append("wallets")
                clar.append("Which wallets was the transfer between?")
        else:
            wid, ambiguous = _pick_wallet(wallets, d.payment_method, None, default_wallet)
            item["wallet_id"] = wid
            if not wid:
                needs.append("wallet")
                clar.append("Create a wallet first (for example Cash or your bank account).")
            elif ambiguous:
                needs.append("wallet")
                clar.append(f"Which wallet did you use for “{d.description or seg}”?")
            sug = cat.suggest(f"{d.description} {d.merchant or ''}", d.kind, d.merchant)
            item.update({"category_id": sug and sug["category_id"], "category_name": sug and sug["name"],
                         "category_confidence": sug and sug["confidence"]})
            if not sug or sug["confidence"] < 0.5:
                needs.append("category")
        wallet = next((w for w in wallets if w["_id"] == item.get("wallet_id")), None)
        if wallet and wallet["currency"] != currency and amount_minor is not None:
            needs.append("currency")
            clar.append(f"You said {currency} but {wallet['name']} is in {wallet['currency']}. Pick a {currency} wallet or change the amount.")
        conf = 0.95 - 0.35 * ("amount" in needs) - 0.2 * ("wallet" in needs or "wallets" in needs) - 0.15 * ("category" in needs) - 0.1 * ("currency" in needs)
        item["confidence"] = round(max(conf, 0.1), 2)
        out.append(item)
    for o in out:
        o.pop("_date", None)
    return {"intent": "log", "transactions": out, "clarifications": clar, "today": today.isoformat(),
            "note": "Review and confirm. Nothing is saved until you do."}
