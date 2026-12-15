"""Profile, preferences, password, data export, audit log and account deletion."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.api.cookies import clear_session_cookies
from app.api.deps import Auth, Client, Db
from app.core import rate_limit
from app.db.mongo import utcnow
from app.schemas.auth import (
    AuditLogOut,
    DeleteAccountRequest,
    PasswordChangeRequest,
    PreferencesOut,
    PreferencesUpdate,
    ProfileUpdate,
    UserOut,
)
from app.services import audit
from app.services import auth as auth_service
from app.services.users import enc, preferences, user_out

router = APIRouter(prefix="/account", tags=["account"])


@router.patch("/profile", response_model=UserOut)
def update_profile(body: ProfileUpdate, ctx: Auth, db: Db, client: Client) -> UserOut:
    if "full_name" in body.model_fields_set:
        db.users.update_one({"_id": ctx.uid}, {"$set": {"full_name": enc(body.full_name or None), "updated_at": utcnow()}})
    audit.record(db, "account.profile_update", user_id=ctx.uid, client=client)
    return UserOut.model_validate(user_out(db.users.find_one({"_id": ctx.uid})))


@router.get("/preferences", response_model=PreferencesOut)
def get_preferences(ctx: Auth) -> PreferencesOut:
    return PreferencesOut.model_validate(preferences(ctx.user))


@router.patch("/preferences", response_model=PreferencesOut)
def update_preferences(body: PreferencesUpdate, ctx: Auth, db: Db, client: Client) -> PreferencesOut:
    changed = body.model_dump(exclude_unset=True)
    current = preferences(ctx.user)
    if "autopilot" in changed and changed["autopilot"] is not None:
        changed["autopilot"] = {**current["autopilot"], **changed["autopilot"]}
    sets = {f"preferences.{k}": v for k, v in changed.items()}
    sets["updated_at"] = utcnow()
    db.users.update_one({"_id": ctx.uid}, {"$set": sets})
    if "base_currency" in changed and changed["base_currency"] != current["base_currency"]:
        from app.services.fx import rebase_user

        rebase_user(db, ctx.uid, changed["base_currency"])
    audit.record(db, "account.preferences_update", user_id=ctx.uid, client=client, details={"fields": sorted(changed)})
    return PreferencesOut.model_validate(preferences(db.users.find_one({"_id": ctx.uid})))


@router.post("/password", status_code=status.HTTP_200_OK)
def change_password(body: PasswordChangeRequest, ctx: Auth, db: Db, client: Client) -> dict[str, int]:
    rate_limit.enforce(f"password:user:{ctx.uid}", "5/900")
    revoked = auth_service.change_password(
        db, ctx.user, current=body.current_password, new=body.new_password,
        current_session_id=ctx.session["_id"], client=client,
    )
    return {"other_sessions_revoked": revoked}


@router.get("/export")
def export_data(ctx: Auth, db: Db, client: Client) -> JSONResponse:
    rate_limit.enforce(f"export:user:{ctx.uid}", "5/3600")
    payload = auth_service.export_account(db, ctx.user)
    audit.record(db, "account.export", user_id=ctx.uid, client=client)
    stamp = datetime.now().strftime("%Y%m%d")
    return JSONResponse(
        jsonable_encoder(payload),
        headers={"Content-Disposition": f'attachment; filename="finora-export-{stamp}.json"', "Cache-Control": "no-store"},
    )


@router.get("/audit-log", response_model=list[AuditLogOut])
def audit_log(ctx: Auth, db: Db, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> list[AuditLogOut]:
    rows = db.audit_logs.find({"user_id": ctx.uid}).sort("created_at", -1).skip(offset).limit(limit)
    return [AuditLogOut.model_validate({**r, "id": r["_id"]}) for r in rows]


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(body: DeleteAccountRequest, ctx: Auth, response: Response, db: Db, client: Client) -> Response:
    rate_limit.enforce(f"delete:user:{ctx.uid}", "5/900")
    auth_service.delete_account(db, ctx.user, password=body.password, totp_code=body.totp_code, client=client)
    clear_session_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
