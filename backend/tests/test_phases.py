"""Phases 3–10: end-to-end over a seeded (fictional) demo account, plus focused unit tests."""

from __future__ import annotations

import io
from datetime import date, timedelta
from decimal import Decimal

import pytest

from tests.conftest import ApiClient, register

API = "/api/v1"


@pytest.fixture
def demo(db) -> ApiClient:
    from app.main import app
    from app.services import demo as demo_service

    info = demo_service.seed_demo_account(db, "demo@example.com", months=5)
    c = ApiClient(app)
    r = c.post(f"{API}/auth/login", json={"email": "demo@example.com", "password": info["password"]})
    assert r.status_code == 200, r.text
    return c


def ok(resp, code=200):
    assert resp.status_code == code, resp.text
    return resp.json()


def test_dashboard_and_every_chart(demo):
    d = ok(demo.get(f"{API}/dashboard"))
    assert d["has_data"] and d["overview"]["income_minor"] >= 0 and d["balances"]["wallets"]
    assert d["health"]["status"] in ("ok", "insufficient_data")
    ids = [c["id"] for c in ok(demo.get(f"{API}/analytics/catalog"))]
    assert len(ids) >= 27
    for period in ("month", "last_12_months"):
        res = ok(demo.get(f"{API}/analytics", params={"charts": ",".join(ids), "period": period}))
        assert [c["id"] for c in res["charts"]] == ids
    sankey = next(c for c in res["charts"] if c["id"] == "money_flow")["data"]
    assert sankey["nodes"] and all(link["value"] > 0 for link in sankey["links"])
    assert demo.get(f"{API}/analytics", params={"charts": "nope"}).status_code == 404


def test_forecasts_health_and_simulations(demo):
    f = ok(demo.get(f"{API}/forecast"))
    assert f["expense"]["status"] == "ok" and len(f["expense"]["points"]) == 3
    p = f["expense"]["points"][0]
    assert p["low"] <= p["value"] <= p["high"]
    cash = ok(demo.get(f"{API}/forecast/cash", params={"days": 30}))
    assert len(cash["series"]) == 30 and cash["kind"] == "estimate"
    ok(demo.get(f"{API}/forecast/month-end"))
    h = ok(demo.get(f"{API}/health-score"))
    assert h["status"] == "ok" and 0 <= h["score"] <= 100 and h["history"]
    ok(demo.get(f"{API}/simulate/twin"))
    wi = ok(demo.post(f"{API}/simulate/what-if", json={"changes": [{"type": "expense_change", "pct": -10}], "months": 12}))
    assert wi["scenario"]["end_balance_minor"] > wi["baseline"]["end_balance_minor"]
    st = ok(demo.get(f"{API}/simulate/stress"))
    assert len(st["scenarios"]) == 6
    fr = ok(demo.get(f"{API}/simulate/freedom"))
    assert fr["fi_target_minor"] > 0
    aff = ok(demo.post(f"{API}/simulate/afford", json={"price_minor": 99_999_900}))
    assert aff["verdict"] == "not_now"
    ok(demo.post(f"{API}/simulate/purchase", json={"name": "Headphones", "price_minor": 500_000, "expected_uses": 300}))


def test_insight_engines(demo):
    ok(demo.get(f"{API}/insights/leaks"))
    ok(demo.get(f"{API}/insights/inflation"))
    b = ok(demo.get(f"{API}/insights/behaviour"))
    assert "health" in b["note"]
    tm = ok(demo.get(f"{API}/insights/time-machine", params={"on": (date.today() - timedelta(days=60)).isoformat()}))
    assert "net_worth_then_minor" in tm
    assert ok(demo.get(f"{API}/insights/timeline"))
    ach = ok(demo.get(f"{API}/achievements"))
    assert any(a["unlocked"] for a in ach["items"]) and ach["points"] > 0


def test_planning_modules(demo):
    b = ok(demo.get(f"{API}/budgets"))
    assert len(b["budgets"]) == 3 and all(x["spent_minor"] >= 0 for x in b["budgets"])
    ok(demo.get(f"{API}/budgets/suggestions"))
    ok(demo.get(f"{API}/budgets/{b['budgets'][0]['id']}/history"))
    g = ok(demo.get(f"{API}/goals"))
    gid = g["goals"][0]["id"]
    assert demo.post(f"{API}/goals/{gid}/contributions", json={"amount_minor": -10**12}).status_code == 422
    ok(demo.post(f"{API}/goals/{gid}/contributions", json={"amount_minor": 100_000}), 201)
    subs = ok(demo.get(f"{API}/subscriptions"))
    assert subs["subscriptions"] and "Cancel with the provider" in subs["subscriptions"][0]["cancel_note"]
    detected = ok(demo.get(f"{API}/subscriptions/detected"))
    assert any(d["cadence"] == "monthly" for d in detected)
    debts = ok(demo.get(f"{API}/debts", params={"extra_monthly_minor": 100_000}))
    assert debts["avalanche"]["feasible"]
    sched = ok(demo.get(f"{API}/debts/{debts['debts'][0]['id']}/schedule", params={"extra_monthly_minor": 100_000}))
    assert sched["prepayment"]["interest_saved_minor"] > 0
    ok(demo.get(f"{API}/recurring"))
    cal = ok(demo.get(f"{API}/calendar", params={"month": date.today().strftime("%Y-%m")}))
    assert cal["days"]
    w = ok(demo.post(f"{API}/wishlist", json={"name": "New phone", "price_minor": 5_000_000}), 201)
    assert w["ready"] is False and w["evaluation"]["verdict"]


def test_agents_proposals_and_notifications(demo):
    runs = ok(demo.post(f"{API}/agents/run", json={}))
    assert len(runs) == 9 and all(r["status"] == "ok" for r in runs), runs
    props = ok(demo.get(f"{API}/proposals"))
    for p in props[:3]:
        res = demo.post(f"{API}/proposals/{p['id']}", json={"approve": True})
        assert res.status_code in (200, 409, 422), res.text
    assert ok(demo.get(f"{API}/notifications"))["items"]
    assert ok(demo.post(f"{API}/notifications/read", json={}))["updated"] >= 1
    assert ok(demo.get(f"{API}/notifications"))["unread"] == 0


def test_rules_engine_applies_on_new_transactions(demo):
    wallets = ok(demo.get(f"{API}/wallets"))["wallets"]
    cash = next(w["id"] for w in wallets if w["name"] == "Cash")
    cats = ok(demo.get(f"{API}/categories"))
    travel = next(c["id"] for c in cats if c["name"] == "Travel")
    rule = {"name": "Trips", "conditions": {"op": "all", "items": [
        {"field": "description", "operator": "contains", "value": "goa"},
        {"op": "any", "items": [{"field": "amount_minor", "operator": "gte", "value": 100_000}, {"field": "tags", "operator": "contains", "value": "trip"}]}]},
        "actions": [{"type": "set_category", "params": {"category_id": travel}}, {"type": "add_tag", "params": {"tag": "goa"}}]}
    assert ok(demo.post(f"{API}/rules/test", json=rule))["scanned"] > 0
    ok(demo.post(f"{API}/rules", json=rule), 201)
    t = ok(demo.post(f"{API}/transactions", json={"kind": "expense", "amount_minor": 250_000, "wallet_id": cash,
                                                  "date": date.today().isoformat(), "description": "Goa hotel"}), 201)
    assert t["category_id"] == travel and "goa" in t["tags"]
    assert ok(demo.get(f"{API}/rules/history"))
    bad = {**rule, "conditions": {"op": "all", "items": [{"field": "amount_minor", "operator": "contains", "value": 1}]}}
    assert demo.post(f"{API}/rules", json=bad).status_code == 422


def test_voice_parse_and_commit(demo):
    r = ok(demo.post(f"{API}/voice/parse", json={"text": "spent 250 on lunch with cash yesterday and 80 on chai"}))
    assert r["intent"] == "log" and [t["amount_minor"] for t in r["transactions"]] == [25_000, 8_000]
    assert r["transactions"][0]["date"] == (date.today() - timedelta(days=1)).isoformat()
    txns = [{k: t[k] for k in ("kind", "amount_minor", "wallet_id", "date", "category_id", "description") if t.get(k) is not None}
            for t in r["transactions"]]
    created = ok(demo.post(f"{API}/voice/commit", json={"transactions": txns}), 201)
    assert created["created"] == 2 and all(i["source"] == "voice" for i in created["items"])
    q = ok(demo.post(f"{API}/voice/parse", json={"text": "how much did I spend on groceries this month"}))
    assert q["intent"] == "query" and q["answer"]["tool"] == "spending"


def test_copilot_tools(demo):
    for question, tool in [("What's my balance?", "balances"), ("How are my budgets?", "budgets"),
                           ("Can I afford 20k for a phone?", "affordability"), ("Will I run out of money this month?", "forecast"),
                           ("What's my health score", "health"), ("Tell me about my loan", "debts"), ("hello", "help")]:
        a = ok(demo.post(f"{API}/copilot/ask", json={"question": question}))
        assert a["tool"] == tool and a["provider"] == "local" and a["answer"]


def _receipt_pdf() -> bytes:
    from reportlab.lib.pagesizes import A6
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A6)
    y = 380
    for line in ["Green Leaf Grocers", "Tax Invoice", "Date: 03/11/2026", "Milk 2 x 56.00", "Bread 45.00", "Apples 120.50",
                 "CGST 5.00", "Grand Total 282.50", "Paid by UPI"]:
        c.drawString(20, y, line)
        y -= 18
    c.save()
    return buf.getvalue()


def test_receipt_pdf_scan_and_confirm(demo):
    r = ok(demo.post(f"{API}/receipts", files={"file": ("receipt.pdf", _receipt_pdf(), "application/pdf")}), 201)
    p = r["parsed"]
    assert r["method"] == "pdf_text" and p["total_minor"] == 28_250 and p["date"] == "2026-11-03"
    assert p["merchant"] == "Green Leaf Grocers" and p["payment_method"] == "upi" and len(p["items"]) == 3
    wallet = ok(demo.get(f"{API}/wallets"))["wallets"][0]["id"]
    t = ok(demo.post(f"{API}/receipts/{r['id']}/confirm", json={"kind": "expense", "amount_minor": p["total_minor"], "wallet_id": wallet,
                                                                "date": p["date"], "merchant": p["merchant"]}), 201)
    assert t["source"] == "receipt" and t["attachments"] == [r["document_id"]]
    img = demo.post(f"{API}/receipts", files={"file": ("photo.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")})
    assert img.status_code == 201 and (img.json()["parsed"] is not None or img.json()["ocr_message"])


def test_vault_reports_and_integrations(demo, db):
    pdf = _receipt_pdf()
    up = ok(demo.post(f"{API}/documents", data={"kind": "warranty", "tags": "tv,electronics",
                                                "expires_on": (date.today() + timedelta(days=10)).isoformat()},
                      files={"file": ("warranty.pdf", pdf, "application/pdf")}), 201)
    stored = db["vault.chunks"].find_one()
    assert b"Green Leaf" not in bytes(stored["data"])
    dl = demo.get(f"{API}/documents/{up['id']}/download")
    assert dl.status_code == 200 and dl.content == pdf and "attachment" in dl.headers["content-disposition"]
    assert ok(demo.get(f"{API}/documents"))["expiring"]
    assert demo.post(f"{API}/documents", files={"file": ("x.exe", b"MZ\x90\x00", "application/octet-stream")}).status_code == 415
    month = date.today().strftime("%Y-%m")
    for fmt, magic in (("pdf", b"%PDF"), ("xlsx", b"PK"), ("csv", "﻿date".encode())):
        r = demo.get(f"{API}/reports/export", params={"format": fmt, "month": month})
        assert r.status_code == 200 and r.content.startswith(magic), fmt
    assert {i["key"] for i in ok(demo.get(f"{API}/integrations"))} >= {"file_import", "account_aggregator", "payments"}


def test_alert_text_import(demo):
    bank = ok(demo.get(f"{API}/wallets"))["wallets"][0]["id"]
    text = ("Rs.1,250.00 debited from A/c XX1234 on 05-11-26 to VPA zomato@upi. Ref 1234\n\n"
            "INR 85,000.00 credited to A/c XX1234 on 01-11-26 by NEFT from ACME DEMO PVT LTD\n\n"
            "Your OTP is 123456. Do not share.")
    rows = ok(demo.post(f"{API}/imports/alerts/preview", json={"wallet_id": bank, "text": text}))["rows"]
    assert [(r["kind"], r["amount_minor"], r["date"]) for r in rows] == [("expense", 125_000, "2026-11-05"), ("income", 8_500_000, "2026-11-01")]


def test_shared_groups(demo, make_client):
    friend = make_client()
    register(friend, email="friend@example.com")
    g = ok(demo.post(f"{API}/groups", json={"name": "Flat", "members": [{"email": "friend@example.com"}, {"name": "Ravi"}]}), 201)
    me, fr, ravi = (m["id"] for m in g["members"])
    ok(demo.post(f"{API}/groups/{g['id']}/expenses", json={"description": "Groceries", "amount_minor": 100_00, "paid_by": me,
                                                           "member_ids": [me, fr, ravi]}), 201)
    d = ok(demo.get(f"{API}/groups/{g['id']}"))
    alloc = d["expenses"][0]["allocations"]
    assert sum(alloc.values()) == 100_00 and sorted(alloc.values()) == [3333, 3333, 3334]
    assert sum(m["balance_minor"] for m in d["members"]) == 0
    assert ok(friend.get(f"{API}/groups"))[0]["id"] == g["id"]
    outsider = make_client()
    register(outsider, email="outsider@example.com")
    assert outsider.get(f"{API}/groups/{g['id']}").status_code == 404
    for s in d["settle_up"]:
        ok(demo.post(f"{API}/groups/{g['id']}/settlements", json={"from_member": s["from"], "to_member": s["to"], "amount_minor": s["amount_minor"]}), 201)
    assert all(m["balance_minor"] == 0 for m in ok(demo.get(f"{API}/groups/{g['id']}"))["members"])


def test_memories_are_encrypted(demo, db):
    m = ok(demo.post(f"{API}/memories", json={"text": "I get paid on the 1st", "pinned": True}), 201)
    raw = db.memories.find_one({"_id": m["id"]})
    assert raw["text"].startswith("gAAAA")
    assert ok(demo.get(f"{API}/memories"))[0]["text"] == "I get paid on the 1st"


def test_scheduler_tick_is_idempotent(db, demo):
    from app.services import scheduler

    db.users.update_many({}, {"$set": {"preferences.autopilot.enabled": True}})
    first = scheduler.tick(db)
    assert first["errors"] == 0 and first["agent_runs"] == 9
    second = scheduler.tick(db)
    assert second["agent_runs"] == 0


def test_demo_account_deletion_removes_everything(demo, db):
    from app.services.auth import USER_COLLECTIONS

    demo.post(f"{API}/documents", files={"file": ("w.pdf", _receipt_pdf(), "application/pdf")})
    # demo accounts have random passwords; delete through the service with a known one
    user = db.users.find_one({"email": "demo@example.com"})
    from app.core import security
    from app.core.request_context import ClientInfo
    from app.services import auth

    db.users.update_one({"_id": user["_id"]}, {"$set": {"password_hash": security.hash_password("a long known password")}})
    auth.delete_account(db, db.users.find_one({"_id": user["_id"]}), password="a long known password", totp_code=None,
                        client=ClientInfo(ip=None, user_agent=None))
    for name in USER_COLLECTIONS:
        assert db[name].count_documents({"user_id": user["_id"]}) == 0, name
    assert db["vault.files"].count_documents({}) == 0


# --- Unit tests ---------------------------------------------------------------------------------

def test_nlp_parser_cases():
    from app.services.nlp import _segments, parse_segment

    today = date(2026, 12, 15)
    cases = {
        "paid 1.5k for electricity bill": ("expense", "1500", None),
        "received salary of 85,000 today": ("income", "85000", "2026-12-15"),
        "kal 200 rupaye chai": ("expense", "200", "2026-12-14"),
        "bought groceries for two thousand five hundred on 5th": ("expense", "2500", "2026-12-05"),
        "spent $12.50 on coffee 3 days ago": ("expense", "12.50", "2026-12-12"),
        "withdrew 2000 from ATM": ("transfer", "2000", None),
        "2 lakh bonus mila": ("income", "200000", None),
    }
    for text, (kind, amount, day) in cases.items():
        d = parse_segment(text, today)
        assert d.kind == kind and d.amount == Decimal(amount), text
        assert (d.date.isoformat() if d.date else None) == day, text
    assert len(_segments("spent 200 on lunch, 80 on coffee and 1,250 at Amazon")) == 3


def test_debt_strategies_math():
    from app.services import debts

    s = debts.schedule(100_000, 12.0, 10_000)
    assert s["months"] == 11 and s["rows"][-1]["balance_minor"] == 0
    assert sum(r["principal_minor"] for r in s["rows"]) == 100_000
    assert debts.schedule(100_000, 24.0, 1_000)["never_paid_off"]
    ds = [{"_id": "a", "name": "Card", "balance_minor": 50_000, "annual_rate_pct": 36, "min_payment_minor": 2_000},
          {"_id": "b", "name": "Loan", "balance_minor": 20_000, "annual_rate_pct": 10, "min_payment_minor": 1_000}]
    av, sn = debts.strategy(ds, "avalanche", 5_000), debts.strategy(ds, "snowball", 5_000)
    assert av["feasible"] and sn["feasible"] and av["total_interest_minor"] <= sn["total_interest_minor"]
    assert sn["order"][0]["id"] == "b"


def test_forecast_needs_history():
    from app.services.forecast import fit

    assert fit([100, 200])["status"] == "insufficient_data"
    res = fit([1000, 1100, 1200, 1300, 1400, 1500, 1600])
    assert res["status"] == "ok" and res["model"] == "trend" and 1650 <= res["points"][0]["value"] <= 1750


def test_rules_evaluation_tree():
    from app.services.rules import evaluate

    t = {"amount_minor": 500, "description": "Uber trip", "tags": ["work"], "date": "2026-12-13", "time": "23:10", "kind": "expense"}
    tree = {"op": "any", "items": [{"field": "hour", "operator": "gte", "value": 22},
                                   {"op": "all", "items": [{"field": "tags", "operator": "contains", "value": "x"}]}]}
    assert evaluate(tree, t)
    assert not evaluate({"op": "all", "items": [{"field": "weekday", "operator": "lt", "value": 5}]}, t)  # Sunday


def test_demo_default_email_can_sign_in(db, client):
    """The CLI default demo e-mail must pass login validation (reserved domains like .local are rejected)."""
    from app.services import demo as demo_service

    info = demo_service.seed_demo_account(db, months=1)
    r = client.post(f"{API}/auth/login", json={"email": info["email"], "password": info["password"]})
    assert r.status_code == 200, r.text
    assert r.json()["is_demo"] is True


def test_debts_overview_without_debts_has_no_strategies(user_client):
    r = user_client.get(f"{API}/debts")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["debts"] == [] and body["snowball"] is None and body["avalanche"] is None


def test_debt_interest_is_charged_once_per_month(user_client):
    # 1,20,000.00 at 12% a year -> 1% = 1,200.00 interest a month.
    debt = user_client.post(f"{API}/debts", json={"name": "Loan", "principal_minor": 12_000_000, "annual_rate_pct": 12,
                                                   "min_payment_minor": 500_000})
    assert debt.status_code == 201, debt.text
    did = debt.json()["id"]
    first = user_client.post(f"{API}/debts/{did}/payments", json={"amount_minor": 300_000, "date": "2026-11-05"}).json()
    assert first["interest_minor"] == 120_000 and first["principal_minor"] == 180_000
    second = user_client.post(f"{API}/debts/{did}/payments", json={"amount_minor": 200_000, "date": "2026-11-20"}).json()
    assert second["interest_minor"] == 0 and second["principal_minor"] == 200_000
    # A partial first payment leaves the rest of that month's interest for the next payment in the month.
    third = user_client.post(f"{API}/debts/{did}/payments", json={"amount_minor": 50_000, "date": "2026-12-02"}).json()
    fourth = user_client.post(f"{API}/debts/{did}/payments", json={"amount_minor": 500_000, "date": "2026-12-15"}).json()
    assert third["principal_minor"] == 0
    assert third["interest_minor"] + fourth["interest_minor"] == round((12_000_000 - 380_000) * 0.01)


def test_tzdata_is_a_declared_dependency():
    # Slim Linux images and Windows have no system time-zone database; without the tzdata package
    # every time zone is rejected and onboarding fails with "Some fields are invalid".
    from pathlib import Path

    reqs = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8").lower()
    assert any(line.strip().startswith("tzdata") for line in reqs.splitlines())


@pytest.mark.parametrize("tz", ["Asia/Kolkata", "Asia/Calcutta", "UTC", "Europe/London", "America/New_York"])
def test_onboarding_accepts_browser_time_zones(user_client, tz):
    r = user_client.patch(f"{API}/account/preferences", json={"base_currency": "INR", "timezone": tz, "locale": "en-IN",
                                                              "theme": "system", "motion_mode": "balanced",
                                                              "onboarding_completed": True})
    assert r.status_code == 200, r.text
