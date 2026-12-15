from tests.conftest import STRONG_PASSWORD, register


def test_sessions_listed_and_current_flagged(user_client, make_client):
    other = make_client()
    other.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": STRONG_PASSWORD})
    sessions = user_client.get("/api/v1/security/sessions").json()
    assert len(sessions) == 2
    assert sum(s["current"] for s in sessions) == 1


def test_user_cannot_revoke_another_users_session(user_client, make_client):
    bob = make_client()
    register(bob, email="bob@example.com")
    bob_session_id = bob.get("/api/v1/security/sessions").json()[0]["id"]
    resp = user_client.delete(f"/api/v1/security/sessions/{bob_session_id}")
    assert resp.status_code == 404  # indistinguishable from "does not exist"
    assert bob.get("/api/v1/auth/me").status_code == 200


def test_audit_log_is_user_scoped(user_client, make_client):
    bob = make_client()
    register(bob, email="bob@example.com")
    bob.patch("/api/v1/account/preferences", json={"theme": "light"})
    asha_actions = [e["action"] for e in user_client.get("/api/v1/account/audit-log").json()]
    assert "account.preferences_update" not in asha_actions


def test_revoke_specific_and_other_sessions(user_client, make_client):
    devices = [make_client() for _ in range(2)]
    for d in devices:
        d.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": STRONG_PASSWORD})
    target = next(s for s in user_client.get("/api/v1/security/sessions").json() if not s["current"])
    assert user_client.delete(f"/api/v1/security/sessions/{target['id']}").status_code == 204
    assert sum(d.get("/api/v1/auth/me").status_code == 401 for d in devices) == 1
    assert user_client.post("/api/v1/security/sessions/revoke-others").json()["revoked"] == 1
    assert all(d.get("/api/v1/auth/me").status_code == 401 for d in devices)
    assert user_client.get("/api/v1/auth/me").status_code == 200


def test_password_change_revokes_other_sessions(user_client, make_client):
    laptop = make_client()
    laptop.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": STRONG_PASSWORD})
    new_pw = "a brand new long passphrase"
    resp = user_client.post("/api/v1/account/password", json={"current_password": STRONG_PASSWORD, "new_password": new_pw})
    assert resp.status_code == 200 and resp.json()["other_sessions_revoked"] == 1
    assert laptop.get("/api/v1/auth/me").status_code == 401
    assert user_client.get("/api/v1/auth/me").status_code == 200
    fresh = make_client()
    assert fresh.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": STRONG_PASSWORD}).status_code == 401
    assert fresh.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": new_pw}).status_code == 200


def test_expired_session_rejected(user_client, db):
    from datetime import timedelta

    from app.db.mongo import utcnow

    db.sessions.update_many({}, {"$set": {"expires_at": utcnow() - timedelta(seconds=1)}})
    assert user_client.get("/api/v1/auth/me").status_code == 401


def test_idle_session_rejected(user_client, db):
    from datetime import timedelta

    from app.db.mongo import utcnow

    db.sessions.update_many({}, {"$set": {"last_seen_at": utcnow() - timedelta(days=30)}})
    assert user_client.get("/api/v1/auth/me").status_code == 401


def test_role_based_access_control(db):
    import pytest

    from app.api.deps import AuthContext, require_role
    from app.core.errors import AppError
    checker = require_role("admin")
    user = {"_id": "u1", "email": "u@example.com", "role": "user"}
    admin = {"_id": "a1", "email": "a@example.com", "role": "admin"}
    with pytest.raises(AppError) as exc:
        checker(AuthContext(user=user, session={}))
    assert exc.value.status_code == 403
    assert checker(AuthContext(user=admin, session={})).user is admin
