from cryptography.fernet import Fernet

from app.core import crypto, security
from app.core.config import get_settings


def test_encrypt_roundtrip_and_ciphertext_differs():
    ct = crypto.encrypt_str("Asha Rao")
    assert ct != "Asha Rao"
    assert crypto.decrypt_str(ct) == "Asha Rao"
    assert crypto.encrypt_str("same") != crypto.encrypt_str("same")  # randomised IV


def test_key_rotation_keeps_old_data_readable(monkeypatch):
    old_ct = crypto.encrypt_str("secret")
    settings = get_settings()
    new_key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "encryption_keys", f"{new_key},{settings.encryption_keys}")
    crypto.reset_crypto_cache()
    try:
        assert crypto.decrypt_str(old_ct) == "secret"
        rotated = crypto.rotate(old_ct)
        assert Fernet(new_key.encode()).decrypt(rotated.encode()) == b"secret"
    finally:
        monkeypatch.undo()
        crypto.reset_crypto_cache()


def test_sensitive_fields_are_encrypted_at_rest(user_client, db):
    raw = db.users.find_one({"email": "asha@example.com"})
    assert "Asha" not in raw["full_name"] and raw["full_name"].startswith("gAAAA")
    assert "password" not in str(raw.get("password_hash", ""))
    assert user_client.get("/api/v1/auth/me").json()["full_name"] == "Asha Rao"


def test_password_hash_is_argon2id_and_verifies():
    h = security.hash_password("a long passphrase here")
    assert h.startswith("$argon2id$")
    assert security.verify_password(h, "a long passphrase here")
    assert not security.verify_password(h, "wrong")
    assert not security.verify_password(None, "anything")
    assert not security.verify_password("not-a-hash", "anything")


def test_password_policy():
    assert not security.check_password_policy("short").ok
    assert not security.check_password_policy("aaaaaaaaaaaaaaaa").ok
    assert not security.check_password_policy("password1234").ok
    assert not security.check_password_policy("ashar-is-great-2026", email="ashar@example.com").ok
    assert security.check_password_policy("correct horse battery staple").ok


def test_totp_verification_rejects_replay():
    import pyotp

    secret = security.new_totp_secret()
    code = pyotp.TOTP(secret).now()
    step = security.verify_totp(secret, code, last_used_step=None)
    assert step is not None
    assert security.verify_totp(secret, code, last_used_step=step) is None
    assert security.verify_totp(secret, "abc123", last_used_step=None) is None
