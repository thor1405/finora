"""Field-level encryption at rest.

Uses ``MultiFernet`` (AES-128-CBC + HMAC-SHA256) so keys can be rotated: new
data is encrypted with the first key, old data stays readable with older keys
until it is re-encrypted with :func:`rotate`.
"""

from __future__ import annotations

import hashlib
import hmac
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings


class DecryptionError(RuntimeError):
    """Raised when ciphertext cannot be decrypted with any configured key."""


@lru_cache
def _fernet() -> MultiFernet:
    keys = get_settings().encryption_key_list
    try:
        return MultiFernet([Fernet(k.encode()) for k in keys])
    except (ValueError, TypeError) as exc:  # malformed key
        raise RuntimeError(
            "FINORA_ENCRYPTION_KEYS contains an invalid Fernet key. "
            "Generate one with `python -m app.cli generate-secrets`."
        ) from exc


def encrypt_str(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_str(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise DecryptionError("Unable to decrypt value with configured keys") from exc


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    try:
        return _fernet().decrypt(token)
    except InvalidToken as exc:
        raise DecryptionError("Unable to decrypt value with configured keys") from exc


def rotate(ciphertext: str) -> str:
    """Re-encrypt a value with the current primary key."""
    return _fernet().rotate(ciphertext.encode("ascii")).decode("ascii")


def keyed_hash(value: str) -> str:
    """Deterministic HMAC-SHA256 used for looking up secrets (e.g. session tokens)
    without storing them in a reversible form."""
    secret = get_settings().session_secret.encode("utf-8")
    return hmac.new(secret, value.encode("utf-8"), hashlib.sha256).hexdigest()


def reset_crypto_cache() -> None:
    """Clear cached key material (used by tests after changing settings)."""
    _fernet.cache_clear()
