"""Password hashing, token generation and TOTP helpers."""

from __future__ import annotations

import secrets
import string
from dataclasses import dataclass
from datetime import UTC, datetime

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

# Argon2id parameters follow OWASP guidance (m=19 MiB, t=2, p=1 minimum);
# we use a slightly stronger profile that stays fast enough for a Raspberry Pi 5.
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2, hash_len=32, salt_len=16)

# A precomputed hash used to equalise timing when the e-mail does not exist,
# so login latency does not reveal which accounts are registered.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


@dataclass(frozen=True)
class PasswordPolicyResult:
    ok: bool
    problems: list[str]


_COMMON_PASSWORDS = {
    "password1234", "123456789012", "qwertyuiop12", "letmein12345", "iloveyou1234",
    "finora123456", "passwordpassword", "welcome12345", "adminadmin12",
}


def check_password_policy(password: str, *, email: str | None = None) -> PasswordPolicyResult:
    """Length-first policy (NIST SP 800-63B): long passphrases beat complexity rules."""
    problems: list[str] = []
    min_len = get_settings().password_min_length
    if len(password) < min_len:
        problems.append(f"Use at least {min_len} characters.")
    if len(password) > 256:
        problems.append("Use at most 256 characters.")
    if password.lower() in _COMMON_PASSWORDS:
        problems.append("This password is too common.")
    if len(set(password)) < 5:
        problems.append("Use a less repetitive password.")
    if email:
        local = email.split("@", 1)[0].lower()
        if len(local) >= 4 and local in password.lower():
            problems.append("Do not include your e-mail address in the password.")
    return PasswordPolicyResult(ok=not problems, problems=problems)


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


# --- TOTP ---------------------------------------------------------------------

def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=get_settings().totp_issuer)


def verify_totp(secret: str, code: str, *, last_used_step: int | None) -> int | None:
    """Verify a TOTP code allowing ±1 step clock drift.

    Returns the matched time-step on success, or ``None``. Codes for a step at or
    before ``last_used_step`` are rejected to prevent replay.
    """
    code = code.strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    totp = pyotp.TOTP(secret)
    now_step = totp.timecode(datetime.now(UTC))
    for step in (now_step - 1, now_step, now_step + 1):
        if last_used_step is not None and step <= last_used_step:
            continue
        if secrets.compare_digest(totp.generate_otp(step), code):
            return step
    return None


_RECOVERY_ALPHABET = string.ascii_lowercase + string.digits


def generate_recovery_codes(count: int = 10) -> list[str]:
    def one() -> str:
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        return f"{raw[:5]}-{raw[5:]}"

    return [one() for _ in range(count)]


def normalise_recovery_code(code: str) -> str:
    return code.strip().lower().replace(" ", "")
