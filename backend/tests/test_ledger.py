"""Ledger invariants: balances, transfers, refunds, idempotency, versions, isolation, imports."""

from __future__ import annotations

import io

from tests.conftest import register

API = "/api/v1"


def wallet(c, name="Cash", kind="cash", **kw):
    r = c.post(f"{API}/wallets", json={"name": name, "kind": kind, **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"] if "id" in r.json() else r.json()["_id"] if "_id" in r.json() else r.json()


def cat(c, name):
    return next(x for x in c.get(f"{API}/categories").json() if x["name"] == name)["id"]


def txn(c, **kw):
    body = {"kind": "expense", "date": "2026-11-10", **kw}
    return c.post(f"{API}/transactions", json=body)


def balances(c):
    return {w["name"]: w["balance_minor"] for w in c.get(f"{API}/wallets").json()["wallets"]}


def test_wallet_balances_follow_postings(user_client):
    cash = wallet(user_client, opening_balance_minor=100_000)
    bank = wallet(user_client, "Bank", "bank")
    assert txn(user_client, amount_minor=25_050, wallet_id=cash, category_id=cat(user_client, "Food & Dining")).status_code == 201
    assert txn(user_client, kind="income", amount_minor=500_000, wallet_id=bank, category_id=cat(user_client, "Salary")).status_code == 201
    assert txn(user_client, kind="transfer", amount_minor=10_000, wallet_id=bank, to_wallet_id=cash).status_code == 201
    assert balances(user_client) == {"Cash": 100_000 - 25_050 + 10_000, "Bank": 490_000}
    summary = user_client.get(f"{API}/wallets").json()
    assert summary["total_minor"] == 100_000 - 25_050 + 500_000


def test_liability_opening_is_negative_and_credit_card_spend_increases_debt(user_client):
    card = wallet(user_client, "Card", "credit_card", opening_balance_minor=20_000)
    txn(user_client, amount_minor=5_000, wallet_id=card)
    assert balances(user_client)["Card"] == -25_000
    assert user_client.get(f"{API}/wallets").json()["liabilities_minor"] == 25_000


def test_validation_rejects_bad_input(user_client):
    cash = wallet(user_client)
    assert txn(user_client, amount_minor=0, wallet_id=cash).status_code == 422
    assert txn(user_client, amount_minor=-5, wallet_id=cash).status_code == 422
    assert txn(user_client, amount_minor=10, wallet_id=cash, date="2026-13-01").status_code == 422
    assert txn(user_client, kind="transfer", amount_minor=10, wallet_id=cash, to_wallet_id=cash).status_code == 422
    assert txn(user_client, kind="adjustment", amount_minor=10, wallet_id=cash).status_code == 422
    salary = cat(user_client, "Salary")
    assert txn(user_client, amount_minor=10, wallet_id=cash, category_id=salary).json()["error"]["code"] == "category_kind_mismatch"


def test_refunds_cannot_exceed_original(user_client):
    cash = wallet(user_client)
    orig = txn(user_client, amount_minor=10_000, wallet_id=cash, merchant="Shoe Store").json()
    assert txn(user_client, kind="refund", amount_minor=6_000, wallet_id=cash, refund_of=orig["id"]).status_code == 201
    r = txn(user_client, kind="refund", amount_minor=5_000, wallet_id=cash, refund_of=orig["id"])
    assert r.status_code == 422 and r.json()["error"]["code"] == "refund_exceeds_original"
    assert user_client.delete(f"{API}/transactions/{orig['id']}").status_code == 409


def test_idempotency_key_replays_instead_of_duplicating(user_client):
    cash = wallet(user_client)
    a = txn(user_client, amount_minor=999, wallet_id=cash, idempotency_key="offline-abc-123").json()
    b = txn(user_client, amount_minor=999, wallet_id=cash, idempotency_key="offline-abc-123").json()
    assert a["id"] == b["id"] and b.get("replayed")
    assert user_client.get(f"{API}/transactions").json()["total"] == 1


def test_possible_duplicates_are_flagged(user_client):
    cash = wallet(user_client)
    txn(user_client, amount_minor=450, wallet_id=cash, merchant="Cafe Mocha")
    second = txn(user_client, amount_minor=450, wallet_id=cash, merchant="Cafe Mocha", date="2026-11-11").json()
    assert second["possible_duplicates"]


def test_optimistic_versioning_and_revisions(user_client):
    cash = wallet(user_client)
    t = txn(user_client, amount_minor=1_000, wallet_id=cash, notes="private note").json()
    ok = user_client.patch(f"{API}/transactions/{t['id']}", json={"amount_minor": 1_500, "expected_version": 1})
    assert ok.status_code == 200 and ok.json()["version"] == 2
    stale = user_client.patch(f"{API}/transactions/{t['id']}", json={"amount_minor": 2_000, "expected_version": 1})
    assert stale.status_code == 409
    revs = user_client.get(f"{API}/transactions/{t['id']}/revisions").json()
    assert [r["action"] for r in revs] == ["create", "update"]
    assert "private note" not in str(revs)
    assert balances(user_client)["Cash"] == -1_500


def test_notes_are_encrypted_at_rest(user_client, db):
    cash = wallet(user_client)
    t = txn(user_client, amount_minor=100, wallet_id=cash, notes="medical bill").json()
    raw = db.transactions.find_one({"_id": t["id"]})
    assert raw["notes"].startswith("gAAAA") and "medical" not in raw["notes"]
    assert user_client.get(f"{API}/transactions/{t['id']}").json()["notes"] == "medical bill"


def test_bulk_is_all_or_nothing(user_client):
    cash = wallet(user_client)
    good = {"kind": "expense", "amount_minor": 100, "wallet_id": cash, "date": "2026-11-01"}
    bad = {**good, "wallet_id": "nope"}
    assert user_client.post(f"{API}/transactions/bulk", json={"transactions": [good, bad]}).status_code == 404
    assert user_client.get(f"{API}/transactions").json()["total"] == 0
    assert user_client.post(f"{API}/transactions/bulk", json={"transactions": [good, good]}).json()["created"] == 2


def test_users_cannot_touch_each_others_ledger(user_client, make_client):
    cash = wallet(user_client)
    t = txn(user_client, amount_minor=100, wallet_id=cash).json()
    other = make_client()
    register(other, email="bob@example.com")
    assert other.get(f"{API}/transactions/{t['id']}").status_code == 404
    assert other.patch(f"{API}/transactions/{t['id']}", json={"amount_minor": 1}).status_code == 404
    assert txn(other, amount_minor=100, wallet_id=cash).status_code == 404
    assert other.get(f"{API}/transactions").json()["total"] == 0


def test_category_delete_requires_reassignment(user_client):
    cash = wallet(user_client)
    food, groceries = cat(user_client, "Food & Dining"), cat(user_client, "Groceries")
    txn(user_client, amount_minor=100, wallet_id=cash, category_id=food)
    assert user_client.delete(f"{API}/categories/{food}").status_code == 409
    assert user_client.delete(f"{API}/categories/{food}?reassign_to={groceries}").json()["moved"] == 1


def test_reconciliation_creates_adjustment(user_client):
    cash = wallet(user_client, opening_balance_minor=10_000, opening_date="2026-01-01")
    r = user_client.post(f"{API}/wallets/{cash}/reconcile", json={"statement_balance_minor": 9_000, "as_of": "2026-11-30", "apply": True})
    assert r.json()["difference_minor"] == -1_000 and r.json()["adjustment_id"]
    assert balances(user_client)["Cash"] == 9_000


def test_foreign_currency_needs_rate_then_converts(user_client):
    usd = wallet(user_client, "USD cash", "foreign_currency", currency="USD")
    t = txn(user_client, amount_minor=1_000, wallet_id=usd).json()
    assert t["postings"][0]["base_amount_minor"] is None
    r = user_client.post(f"{API}/fx/rates", json={"base": "USD", "quote": "INR", "rate": "83.25", "date": "2026-11-01"})
    assert r.status_code == 201 and r.json()["conversions_filled"] == 1
    t = user_client.get(f"{API}/transactions/{t['id']}").json()
    assert t["postings"][0]["base_amount_minor"] == -83_250


def test_csv_import_preview_and_commit_is_idempotent(user_client):
    bank = wallet(user_client, "Bank", "bank")
    csv = b"Date,Narration,Debit,Credit\n05/11/2026,SWIGGY ORDER,\"1,250.00\",\n06/11/2026,SALARY NOV,,\"85,000.00\"\n"
    preview = user_client.post(f"{API}/imports/preview", data={"wallet_id": bank},
                               files={"file": ("stmt.csv", io.BytesIO(csv), "text/csv")})
    assert preview.status_code == 200, preview.text
    rows = preview.json()["rows"]
    assert [(r["kind"], r["amount_minor"], r["date"]) for r in rows] == [("expense", 125_000, "2026-11-05"), ("income", 8_500_000, "2026-11-06")]
    body = {"wallet_id": bank, "rows": [{k: r[k] for k in ("row", "date", "description", "kind", "amount_minor", "category_id", "idempotency_key")}
                                        for r in rows]}
    assert user_client.post(f"{API}/imports/commit", json=body).status_code == 201
    user_client.post(f"{API}/imports/commit", json=body)
    assert user_client.get(f"{API}/transactions").json()["total"] == 2
    again = user_client.post(f"{API}/imports/preview", data={"wallet_id": bank}, files={"file": ("stmt.csv", io.BytesIO(csv), "text/csv")})
    assert all(r["already_imported"] for r in again.json()["rows"])
