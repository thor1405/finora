"""Security centre: active sessions and two-factor authentication."""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import Auth, Client, Db
from app.core import rate_limit
from app.schemas.auth import ReauthRequest, RecoveryCodesOut, SessionOut, TotpCodeRequest, TotpSetupOut
from app.services import audit
from app.services import auth as auth_service

router = APIRouter(prefix="/security", tags=["security"])


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(ctx: Auth, db: Db) -> list[SessionOut]:
    return [
        SessionOut(id=s["_id"], created_at=s["created_at"], last_seen_at=s["last_seen_at"], expires_at=s["expires_at"],
                   ip_address=s.get("ip_address"), user_agent=s.get("user_agent"), current=s["_id"] == ctx.session["_id"])
        for s in auth_service.list_sessions(db, ctx.user)
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(session_id: str, ctx: Auth, db: Db, client: Client) -> None:
    auth_service.revoke_session(db, ctx.user, session_id, client)


@router.post("/sessions/revoke-others")
def revoke_other_sessions(ctx: Auth, db: Db, client: Client) -> dict[str, int]:
    count = auth_service.revoke_all_sessions(db, ctx.user, except_id=ctx.session["_id"])
    audit.record(db, "session.revoke_others", user_id=ctx.uid, client=client, details={"count": count})
    return {"revoked": count}


@router.post("/2fa/setup", response_model=TotpSetupOut)
def begin_2fa(ctx: Auth, db: Db, client: Client) -> TotpSetupOut:
    secret, uri = auth_service.begin_totp_setup(db, ctx.user, client)
    return TotpSetupOut(secret=secret, provisioning_uri=uri)


@router.post("/2fa/confirm", response_model=RecoveryCodesOut)
def confirm_2fa(body: TotpCodeRequest, ctx: Auth, db: Db, client: Client) -> RecoveryCodesOut:
    rate_limit.enforce(f"2fa:user:{ctx.uid}", "10/300")
    user = db.users.find_one({"_id": ctx.uid})
    return RecoveryCodesOut(recovery_codes=auth_service.confirm_totp_setup(db, user, body.code, client))


@router.post("/2fa/disable", status_code=status.HTTP_204_NO_CONTENT)
def disable_2fa(body: ReauthRequest, ctx: Auth, db: Db, client: Client) -> None:
    rate_limit.enforce(f"2fa:user:{ctx.uid}", "10/300")
    auth_service.disable_totp(db, ctx.user, password=body.password, totp_code=body.totp_code, client=client)


@router.post("/2fa/recovery-codes", response_model=RecoveryCodesOut)
def regenerate_codes(body: ReauthRequest, ctx: Auth, db: Db, client: Client) -> RecoveryCodesOut:
    rate_limit.enforce(f"2fa:user:{ctx.uid}", "10/300")
    auth_service.reauthenticate(db, ctx.user, password=body.password, totp_code=body.totp_code)
    return RecoveryCodesOut(recovery_codes=auth_service.regenerate_recovery_codes(db, ctx.user, client))
