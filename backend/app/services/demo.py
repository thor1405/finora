"""Demo mode: a separate account filled with clearly-fictional sample data.

The demo user is flagged ``is_demo`` and the UI shows a permanent "Demo data"
banner. Data is generated from a fixed seed relative to today, so it is
reproducible and never presented as anyone's real finances. Demo data is
never mixed into a real account.
"""

from __future__ import annotations

import random
import secrets
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database

from app.core.errors import AppError
from app.core.request_context import ClientInfo
from app.services import auth, budgets, debts, goals, ledger, recurring, subscriptions, txview

SPEND = [  # category, merchants, min, max (INR), probability per day
    ("Groceries", ["FreshMart (demo)", "Corner Kirana (demo)"], 180, 1400, 0.35),
    ("Food delivery", ["QuickBite (demo)", "Tiffin Express (demo)"], 150, 650, 0.3),
    ("Coffee & snacks", ["Bean There Cafe (demo)", "Chai Point Stall (demo)"], 40, 260, 0.45),
    ("Transport", ["CityCab (demo)", "Metro card top-up (demo)"], 60, 420, 0.4),
    ("Fuel", ["Highway Fuels (demo)"], 800, 2200, 0.06),
    ("Shopping", ["MegaStore Online (demo)", "Style Street (demo)"], 400, 4200, 0.08),
    ("Entertainment", ["Starlight Cinema (demo)"], 250, 900, 0.05),
    ("Health", ["Wellness Pharmacy (demo)"], 120, 1600, 0.04),
    ("Personal care", ["Trim & Shine Salon (demo)"], 250, 900, 0.03),
]


def seed_demo_account(db: Database, email: str = "demo@example.com", months: int = 5) -> dict[str, Any]:
    email = email.strip().lower()
    if db.users.find_one({"email": email}):
        existing = db.users.find_one({"email": email})
        if not existing.get("is_demo"):
            raise AppError("email_taken", "That e-mail belongs to a real account.", 409)
        raise AppError("demo_exists", "The demo account already exists. Delete it from Settings to recreate it.", 409)
    password = "sample-" + secrets.token_urlsafe(12)
    client = ClientInfo(ip="127.0.0.1", user_agent="finora-cli")
    user = auth.register(db, email=email, password=password, full_name="Demo User", client=client, is_demo=True)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"preferences.onboarding_completed": True, "preferences.base_currency": "INR"}})
    user = db.users.find_one({"_id": user["_id"]})
    rng = random.Random(20260101)  # noqa: S311 - reproducible fake data, not security
    today = date.today()
    start = txview.add_months(today.replace(day=1), -(months - 1))
    bank = ledger.create_wallet(db, user, {"name": "Demo Bank", "kind": "bank", "opening_balance_minor": 8_500_000, "opening_date": start.isoformat()})
    cash = ledger.create_wallet(db, user, {"name": "Cash", "kind": "cash", "opening_balance_minor": 400_000, "opening_date": start.isoformat()})
    card = ledger.create_wallet(db, user, {"name": "Demo Credit Card", "kind": "credit_card", "credit_limit_minor": 15_000_000,
                                           "opening_date": start.isoformat()})
    cats = {c["name"]: c["_id"] for c in ledger.list_categories(db, user["_id"])}
    items: list[dict[str, Any]] = []
    d = start
    while d <= today:
        if d.day == 1:
            items.append({"kind": "income", "amount_minor": 8_500_000, "wallet_id": bank["_id"], "date": d.isoformat(),
                          "category_id": cats["Salary"], "description": "Salary (demo employer)"})
            items.append({"kind": "expense", "amount_minor": 2_200_000, "wallet_id": bank["_id"], "date": d.isoformat(),
                          "category_id": cats["Rent & Housing"], "description": "Rent (demo)", "payment_method": "net_banking"})
        if d.day == 5:
            items.append({"kind": "expense", "amount_minor": 64_900, "wallet_id": card["_id"], "date": d.isoformat(),
                          "category_id": cats["Subscriptions"], "merchant": "StreamFlix (demo)", "payment_method": "credit_card"})
            items.append({"kind": "expense", "amount_minor": rng.randint(180_000, 320_000), "wallet_id": bank["_id"], "date": d.isoformat(),
                          "category_id": cats["Utilities"], "merchant": "City Power (demo)", "payment_method": "upi"})
        if d.day == 12:
            items.append({"kind": "expense", "amount_minor": 11_900, "wallet_id": card["_id"], "date": d.isoformat(),
                          "category_id": cats["Subscriptions"], "merchant": "TuneBox Music (demo)", "payment_method": "credit_card"})
        if d.day == 20 and rng.random() < 0.6:
            items.append({"kind": "income", "amount_minor": rng.randint(800_000, 2_000_000), "wallet_id": bank["_id"], "date": d.isoformat(),
                          "category_id": cats["Freelance"], "description": "Freelance project (demo client)"})
        for cat, merchants, lo, hi, p in SPEND:
            weekend = 1.5 if d.weekday() >= 5 else 1.0
            if rng.random() < p * weekend:
                method = rng.choice(["upi", "upi", "cash", "credit_card"])
                wallet = {"cash": cash["_id"], "credit_card": card["_id"]}.get(method, bank["_id"])
                items.append({"kind": "expense", "amount_minor": rng.randint(lo, hi) * 100, "wallet_id": wallet, "date": d.isoformat(),
                              "time": f"{rng.randint(8, 22):02d}:{rng.choice(['05', '20', '35', '50'])}", "category_id": cats[cat],
                              "merchant": rng.choice(merchants), "payment_method": method, "impulse": cat == "Shopping" and rng.random() < 0.3})
        if d.day == 25:
            items.append({"kind": "transfer", "amount_minor": 1_500_000, "wallet_id": bank["_id"], "to_wallet_id": card["_id"],
                          "date": d.isoformat(), "description": "Card bill payment (demo)"})
        d += timedelta(days=1)
    for i in range(0, len(items), 400):
        ledger.create_bulk(db, user, items[i:i + 400], source="demo")
    db.transactions.update_many({"user_id": user["_id"]}, {"$addToSet": {"tags": "demo"}})
    budgets.create(db, user, {"name": "Eating out", "category_ids": [cats["Food & Dining"]], "limit_minor": 800_000, "rollover": True})
    budgets.create(db, user, {"name": "Groceries", "category_ids": [cats["Groceries"]], "limit_minor": 900_000})
    budgets.create(db, user, {"name": "Getting around", "category_ids": [cats["Transport"], cats["Fuel"]], "limit_minor": 600_000})
    g = goals.create(db, user, {"name": "Emergency fund", "kind": "emergency_fund", "target_minor": 30_000_000,
                                "target_date": txview.add_months(today, 12).isoformat(), "priority": 1})
    goals.contribute(db, user, g["_id"], 4_000_000, start.isoformat(), "Demo starting amount")
    goals.create(db, user, {"name": "Weekend trip", "kind": "vacation", "target_minor": 4_500_000,
                            "target_date": txview.add_months(today, 4).isoformat(), "priority": 2})
    subscriptions.create(db, user, {"name": "StreamFlix (demo)", "merchant": "StreamFlix (demo)", "amount_minor": 64_900, "cadence": "monthly",
                                    "next_due": txview.add_months(today.replace(day=5), 1 if today.day >= 5 else 0).isoformat(),
                                    "category_id": cats["Subscriptions"], "wallet_id": card["_id"]})
    debts.create(db, user, {"name": "Demo bike loan", "kind": "car_loan", "principal_minor": 9_000_000, "balance_minor": 6_200_000,
                            "annual_rate_pct": 10.5, "min_payment_minor": 320_000, "due_day": 7, "lender": "Demo Finance Ltd"})
    recurring.create(db, user, {"name": "Rent", "kind": "expense", "amount_minor": 2_200_000, "wallet_id": bank["_id"],
                                "category_id": cats["Rent & Housing"], "cadence": "monthly",
                                "next_date": txview.add_months(today.replace(day=1), 1).isoformat(), "auto_create": False})
    return {"email": email, "password": password, "user_id": user["_id"], "transactions": len(items)}
