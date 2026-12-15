from tests.conftest import STRONG_PASSWORD, register


def test_register_sets_secure_cookies_and_returns_profile(client):
    resp = register(client, full_name="Asha Rao")
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "asha@example.com"
    assert body["full_name"] == "Asha Rao"
    assert body["preferences"]["base_currency"] == "INR"
    assert "password_hash" not in body and "totp_secret" not in body
    cookies = resp.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("finora_session="))
    csrf_cookie = next(c for c in cookies if c.startswith("finora_csrf="))
    assert "HttpOnly" in session_cookie and "SameSite=lax" in session_cookie
    assert "HttpOnly" not in csrf_cookie


def test_email_is_case_insensitive_and_unique(client, make_client):
    assert register(client, email="Asha@Example.com").status_code == 201
    resp = register(make_client(), email="asha@example.com")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "email_taken"


def test_weak_password_rejected(client):
    resp = register(client, password="short")
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "weak_password"


def test_validation_errors_never_echo_input(client):
    resp = client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": "SuperSecret!!"})
    assert resp.status_code == 422
    assert "SuperSecret" not in resp.text


def test_unknown_fields_rejected(client):
    resp = client.post("/api/v1/auth/register", json={"email": "a@example.com", "password": STRONG_PASSWORD, "role": "admin"})
    assert resp.status_code == 422


def test_login_logout_flow(client, make_client):
    register(client)
    c2 = make_client()
    bad = c2.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "wrong password here"})
    assert bad.status_code == 401
    unknown = c2.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong password here"})
    # Same response for wrong password and unknown account (no enumeration)
    assert unknown.status_code == 401 and unknown.json() == bad.json()

    ok = c2.post("/api/v1/auth/login", json={"email": "ASHA@example.com", "password": STRONG_PASSWORD})
    assert ok.status_code == 200
    assert c2.get("/api/v1/auth/me").status_code == 200

    assert c2.post("/api/v1/auth/logout").status_code == 204
    # Old token must be dead even if a copy was kept
    assert c2.get("/api/v1/auth/me").status_code == 401


def test_stolen_session_token_rejected_after_logout(client, make_client):
    register(client)
    token = client.cookies.get("finora_session")
    client.post("/api/v1/auth/logout")
    attacker = make_client()
    attacker.cookies.set("finora_session", token)
    assert attacker.get("/api/v1/auth/me").status_code == 401


def test_unauthenticated_access_denied(client):
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "not_authenticated"


def test_csrf_required_for_authenticated_mutations(user_client):
    # Bypass the helper that adds the header automatically
    from fastapi.testclient import TestClient

    raw = TestClient(user_client.app, cookies=user_client.cookies)
    resp = raw.patch("/api/v1/account/preferences", json={"theme": "dark"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "csrf_failed"
    resp = raw.patch("/api/v1/account/preferences", json={"theme": "dark"}, headers={"X-CSRF-Token": "forged"})
    assert resp.status_code == 403
    assert user_client.patch("/api/v1/account/preferences", json={"theme": "dark"}).status_code == 200


def test_form_posts_rejected(client):
    resp = client.post(
        "/api/v1/auth/login",
        content="email=a@b.com&password=x",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert resp.status_code == 415


def test_login_rate_limited(client):
    register(client)
    codes = [
        client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "wrong password here"}).status_code
        for _ in range(12)
    ]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429
    resp = client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": STRONG_PASSWORD})
    assert resp.status_code == 429 and "retry-after" in resp.headers


def test_security_headers(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["cache-control"] == "no-store"


def test_failed_login_is_audited(user_client, make_client):
    make_client().post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "wrong password here"})
    actions = [e["action"] for e in user_client.get("/api/v1/account/audit-log").json()]
    assert "auth.login_failed" in actions and "auth.register" in actions
