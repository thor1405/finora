"""Registration, login, logout and current-user endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.cookies import clear_session_cookies, set_session_cookies
from app.api.deps import Auth, Client, DbSession
from app.core import rate_limit
from app.core.config import get_settings
from app.db.mongo import utcnow
from app.schemas.auth import LoginRequest, RegisterRequest, UserOut
from app.services import audit
from app.services import auth as auth_service
from app.services.users import user_out

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, response: Response, db: DbSession, client: Client) -> UserOut:
    rate_limit.enforce(f"register:ip:{client.ip}", get_settings().register_rate_limit)
    user = auth_service.register(db, email=body.email, password=body.password, full_name=body.full_name, client=client)
    user["last_login_at"] = utcnow()
    db.users.update_one({"_id": user["_id"]}, {"$set": {"last_login_at": user["last_login_at"]}})
    issued = auth_service.issue_session(db, user, client)
    set_session_cookies(response, issued)
    return UserOut.model_validate(user_out(user))


@router.post("/login", response_model=UserOut)
def login(body: LoginRequest, response: Response, db: DbSession, client: Client) -> UserOut:
    spec = get_settings().login_rate_limit
    rate_limit.enforce(f"login:ip:{client.ip}", spec)
    rate_limit.enforce(f"login:email:{body.email}", spec)
    user = auth_service.authenticate(
        db,
        email=body.email,
        password=body.password,
        totp_code=body.totp_code,
        recovery_code=body.recovery_code,
        client=client,
    )
    issued = auth_service.issue_session(db, user, client)
    audit.record(db, "auth.login", user_id=user["_id"], client=client, entity_type="session", entity_id=issued.session["_id"])
    set_session_cookies(response, issued)
    return UserOut.model_validate(user_out(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(ctx: Auth, response: Response, db: DbSession, client: Client) -> Response:
    db.sessions.update_one({"_id": ctx.session["_id"]}, {"$set": {"revoked_at": utcnow()}})
    audit.record(db, "auth.logout", user_id=ctx.uid, client=client)
    clear_session_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def me(ctx: Auth, request: Request) -> UserOut:
    return UserOut.model_validate(user_out(ctx.user))
