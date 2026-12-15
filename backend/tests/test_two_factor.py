import pyotp

from tests.conftest import STRONG_PASSWORD


def _enable_2fa(client):
    setup = client.post("/api/v1/security/2fa/setup").json()
    totp = pyotp.TOTP(setup["secret"])
    resp = client.post("/api/v1/security/2fa/confirm", json={"code": totp.now()})
    assert resp.status_code == 200, resp.text
    return totp, resp.json()["recovery_codes"], setup


def _login(c, **extra):
    return c.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": STRONG_PASSWORD, **extra})


def test_enable_2fa_and_login_requires_code(user_client, make_client):
    totp, codes, setup = _enable_2fa(user_client)
    assert setup["provisioning_uri"].startswith("otpauth://totp/FINORA:")
    assert len(codes) == 10 and len(set(codes)) == 10
    assert user_client.get("/api/v1/auth/me").json()["totp_enabled"] is True

    c = make_client()
    first = _login(c)
    assert first.status_code == 401 and first.json()["error"]["code"] == "two_factor_required"
    assert _login(c, totp_code="000000").json()["error"]["code"] == "invalid_two_factor"
    # The code used during setup cannot be replayed; use the next step's code.
    next_code = totp.at(totp.timecode(__import__("datetime").datetime.now()) * 30 + 30)
    assert _login(c, totp_code=next_code).status_code == 200


def test_recovery_codes_are_single_use(user_client, make_client):
    _, codes, _ = _enable_2fa(user_client)
    assert _login(make_client(), recovery_code=codes[0].upper()).status_code == 200
    reused = _login(make_client(), recovery_code=codes[0])
    assert reused.status_code == 401


def test_wrong_password_with_2fa_does_not_reveal_2fa_status(user_client, make_client):
    _enable_2fa(user_client)
    resp = make_client().post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "wrong password here"})
    assert resp.json()["error"]["code"] == "invalid_credentials"


def test_disable_2fa_requires_password_and_code(user_client):
    totp, codes, _ = _enable_2fa(user_client)
    resp = user_client.post("/api/v1/security/2fa/disable", json={"password": STRONG_PASSWORD})
    assert resp.json()["error"]["code"] == "two_factor_required"
    resp = user_client.post("/api/v1/security/2fa/disable", json={"password": "nope nope nope", "totp_code": "123456"})
    assert resp.status_code == 401
    future = totp.at(totp.timecode(__import__("datetime").datetime.now()) * 30 + 30)
    resp = user_client.post("/api/v1/security/2fa/disable", json={"password": STRONG_PASSWORD, "totp_code": future})
    assert resp.status_code == 204
    assert user_client.get("/api/v1/auth/me").json()["totp_enabled"] is False


def test_cannot_confirm_without_setup(user_client):
    resp = user_client.post("/api/v1/security/2fa/confirm", json={"code": "123456"})
    assert resp.status_code == 400
