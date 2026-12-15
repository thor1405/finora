"""FastAPI dependencies for authentication, CSRF and authorisation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request, status
from pymongo.database import Database

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.request_context import ClientInfo, client_info
from app.db.mongo import get_db
from app.services import auth as auth_service

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

Db = Annotated[Database, Depends(get_db)]
DbSession = Db  # backwards-compatible alias


def get_client(request: Request) -> ClientInfo:
    return client_info(request)


Client = Annotated[ClientInfo, Depends(get_client)]


@dataclass
class AuthContext:
    user: dict[str, Any]
    session: dict[str, Any]

    @property
    def uid(self) -> str:
        return self.user["_id"]


def get_auth(request: Request, db: Db) -> AuthContext:
    """Resolve the session cookie; enforce the CSRF token on every unsafe method."""
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    resolved = auth_service.resolve_session(db, token) if token else None
    if resolved is None:
        raise AppError("not_authenticated", "Please sign in to continue.", status.HTTP_401_UNAUTHORIZED)
    session, user = resolved
    if request.method not in SAFE_METHODS:
        if not auth_service.verify_csrf(session, request.headers.get(settings.csrf_header_name)):
            raise AppError("csrf_failed", "Security token missing or invalid. Refresh and try again.", 403)
    return AuthContext(user=user, session=session)


Auth = Annotated[AuthContext, Depends(get_auth)]


def require_role(*roles: str) -> Callable[[AuthContext], AuthContext]:
    allowed = {str(r) for r in roles}

    def checker(ctx: Auth) -> AuthContext:
        if ctx.user.get("role", "user") not in allowed:
            raise AppError("forbidden", "You do not have permission to do that.", status.HTTP_403_FORBIDDEN)
        return ctx

    return checker
