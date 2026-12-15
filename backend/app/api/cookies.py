"""Session and CSRF cookie helpers."""

from __future__ import annotations

from fastapi import Response

from app.core.config import get_settings
from app.services.auth import IssuedSession


def set_session_cookies(response: Response, issued: IssuedSession) -> None:
    s = get_settings()
    max_age = s.session_ttl_hours * 3600
    common = {"max_age": max_age, "secure": s.cookie_secure, "samesite": "lax", "domain": s.cookie_domain, "path": "/"}
    # Session token: never readable from JavaScript.
    response.set_cookie(s.session_cookie_name, issued.token, httponly=True, **common)  # type: ignore[arg-type]
    # CSRF token: readable by our own JS so it can be echoed in a header
    # (double-submit). A cross-site attacker cannot read it.
    response.set_cookie(s.csrf_cookie_name, issued.csrf_token, httponly=False, **common)  # type: ignore[arg-type]


def clear_session_cookies(response: Response) -> None:
    s = get_settings()
    for name in (s.session_cookie_name, s.csrf_cookie_name):
        response.delete_cookie(name, path="/", domain=s.cookie_domain, secure=s.cookie_secure, samesite="lax")
