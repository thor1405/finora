
from app.services.auth import USER_COLLECTIONS
from tests.conftest import STRONG_PASSWORD


def test_update_preferences_with_validation(user_client):
    ok = user_client.patch(
        "/api/v1/account/preferences",
        json={"base_currency": "kwd", "motion_mode": "minimal", "timezone": "Asia/Kuwait"},
    )
    assert ok.status_code == 200
    assert ok.json()["base_currency"] == "KWD" and ok.json()["motion_mode"] == "minimal"
    assert user_client.patch("/api/v1/account/preferences", json={"base_currency": "XYZ"}).status_code == 422
    assert user_client.patch("/api/v1/account/preferences", json={"timezone": "Mars/Olympus"}).status_code == 422
    assert user_client.patch("/api/v1/account/preferences", json={"motion_mode": "wild"}).status_code == 422


def test_profile_update(user_client):
    resp = user_client.patch("/api/v1/account/profile", json={"full_name": "Asha R."})
    assert resp.json()["full_name"] == "Asha R."


def test_export_contains_profile_but_no_secrets(user_client):
    resp = user_client.get("/api/v1/account/export")
    assert resp.status_code == 200
    assert "attachment" in resp.headers["content-disposition"]
    data = resp.json()
    assert data["profile"]["email"] == "asha@example.com"
    assert data["preferences"]["base_currency"] == "INR"
    text = resp.text
    assert "argon2" not in text and "password_hash" not in text and "token_hash" not in text


def test_delete_account_requires_confirmation_and_password(user_client):
    assert user_client.request("DELETE", "/api/v1/account", json={"password": STRONG_PASSWORD, "confirm": "yes"}).status_code == 422
    wrong = user_client.request(
        "DELETE", "/api/v1/account", json={"password": "wrong password here", "confirm": "DELETE MY ACCOUNT"}
    )
    assert wrong.status_code == 401


def test_delete_account_cascades_and_keeps_pseudonymous_audit(user_client, db):
    resp = user_client.request(
        "DELETE", "/api/v1/account", json={"password": STRONG_PASSWORD, "confirm": "DELETE MY ACCOUNT"}
    )
    assert resp.status_code == 204
    assert db.users.count_documents({}) == 0
    for name in USER_COLLECTIONS:
        assert db[name].count_documents({}) == 0, name
    assert db["vault.files"].count_documents({}) == 0
    logs = list(db.audit_logs.find())
    assert logs and all(log["user_id"] is None for log in logs)
    deleted = next(log for log in logs if log["action"] == "account.deleted")
    assert "asha" not in str(deleted["details"])
    assert user_client.get("/api/v1/auth/me").status_code == 401


def test_meta_endpoints(client):
    cur = client.get("/api/v1/meta/currencies").json()
    kwd = next(c for c in cur if c["code"] == "KWD")
    assert kwd["exponent"] == 3
    assert client.get("/api/v1/meta/password-policy").json()["min_length"] == 12
