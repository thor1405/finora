"""Voice / quick-add parsing, receipts, copilot, notifications, rules, agents and memory (phases 4, 6, 8)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Query, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import Auth, Client, Db
from app.api.v1.ledger import _read_upload
from app.core import rate_limit
from app.core.errors import AppError
from app.schemas.ledger import TransactionIn
from app.services import agents, copilot, ledger, llm, memory, nlp, notifications, receipts, rules

router = APIRouter(tags=["assistant"])
Text = Annotated[str, StringConstraints(min_length=1, max_length=1000, strip_whitespace=True)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Voice / natural language -------------------------------------------------------------------

class ParseIn(Strict):
    text: Text
    source: Literal["voice", "text"] = "text"


@router.post("/voice/parse")
def parse(body: ParseIn, ctx: Auth, db: Db) -> dict[str, Any]:
    rate_limit.enforce(f"nlp:user:{ctx.uid}", "120/60")
    result = nlp.parse(db, ctx.user, body.text)
    if result["intent"] == "query":
        result["answer"] = copilot.answer(db, ctx.user, body.text)
    return result


class VoiceCommitIn(Strict):
    transactions: list[TransactionIn] = Field(min_length=1, max_length=20)
    source: Literal["voice", "text"] = "voice"


@router.post("/voice/commit", status_code=status.HTTP_201_CREATED)
def voice_commit(body: VoiceCommitIn, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    created = ledger.create_bulk(db, ctx.user, [t.model_dump(exclude_none=True) for t in body.transactions], source=body.source, client=client)
    for t in created:
        ledger._after_change(db, ctx.user, t)  # noqa: SLF001 - run rules for each confirmed entry
    return {"created": len(created), "items": [ledger.serialize_transaction(t) for t in created]}


@router.get("/voice/status")
def voice_status(ctx: Auth) -> dict[str, Any]:
    from app.core.config import get_settings

    return {"browser_speech": "Uses your browser's built-in speech recognition where available (Chrome/Edge send audio to their own speech service).",
            "server_stt": get_settings().stt_provider, "server_stt_available": False if get_settings().stt_provider == "none" else None,
            "typing_fallback": True}


# --- Receipts -------------------------------------------------------------------------------

@router.get("/receipts")
def list_receipts(ctx: Auth, db: Db) -> dict[str, Any]:
    return {"items": receipts.list_receipts(db, ctx.uid), "ocr": receipts.ocr_status()}


@router.post("/receipts", status_code=status.HTTP_201_CREATED)
async def scan(ctx: Auth, db: Db, file: UploadFile = File(...), text: str | None = Form(None)) -> dict[str, Any]:
    rate_limit.enforce(f"receipt:user:{ctx.uid}", "60/3600")
    content = await _read_upload(file)
    return receipts.scan(db, ctx.user, file.filename or "receipt", content, (text or "").strip()[:20000] or None)


class ReparseIn(Strict):
    text: Annotated[str, StringConstraints(min_length=1, max_length=20000)]


@router.post("/receipts/{rid}/text")
def reparse(rid: str, body: ReparseIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return receipts.reparse(db, ctx.user, rid, body.text)


@router.post("/receipts/{rid}/confirm", status_code=status.HTTP_201_CREATED)
def confirm(rid: str, body: TransactionIn, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    return receipts.confirm(db, ctx.user, rid, body.model_dump(exclude_none=True), client)


# --- Copilot ----------------------------------------------------------------------------------

class AskIn(Strict):
    question: Text


@router.post("/copilot/ask")
def ask(body: AskIn, ctx: Auth, db: Db) -> dict[str, Any]:
    rate_limit.enforce(f"copilot:user:{ctx.uid}", "60/600")
    return copilot.answer(db, ctx.user, body.question)


@router.get("/copilot/status")
def copilot_status(ctx: Auth) -> dict[str, Any]:
    from app.services.users import preferences

    return {**llm.status(), "consent": preferences(ctx.user).get("ai_external_processing_consent", False)}


# --- Notifications --------------------------------------------------------------------------------

@router.get("/notifications")
def list_notifications(ctx: Auth, db: Db, unread: bool = False, limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    return notifications.list_for(db, ctx.uid, unread, limit)


class ReadIn(Strict):
    ids: list[str] | None = Field(default=None, max_length=200)


@router.post("/notifications/read")
def mark_read(body: ReadIn, ctx: Auth, db: Db) -> dict[str, int]:
    return {"updated": notifications.mark_read(db, ctx.uid, body.ids)}


@router.delete("/notifications/{nid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notification(nid: str, ctx: Auth, db: Db) -> None:
    notifications.delete(db, ctx.uid, nid)


# --- Rules -------------------------------------------------------------------------------------

class RuleAction(Strict):
    type: Literal[rules.ACTIONS]  # type: ignore[valid-type]
    params: dict[str, Any] = Field(default_factory=dict)


class RuleIn(Strict):
    name: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    conditions: dict[str, Any]
    actions: list[RuleAction] = Field(min_length=1, max_length=10)
    priority: int = Field(default=100, ge=1, le=1000)
    enabled: bool = True
    stop_processing: bool = False


class RulePatch(Strict):
    name: Annotated[str, StringConstraints(min_length=1, max_length=80)] | None = None
    conditions: dict[str, Any] | None = None
    actions: list[RuleAction] | None = Field(default=None, min_length=1, max_length=10)
    priority: int | None = Field(default=None, ge=1, le=1000)
    enabled: bool | None = None
    stop_processing: bool | None = None


def _rule_out(r: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in r.items() if k not in ("_id", "user_id")} | {"id": r["_id"]}


@router.get("/rules")
def list_rules(ctx: Auth, db: Db) -> dict[str, Any]:
    return {"items": [_rule_out(r) for r in db.rules.find({"user_id": ctx.uid}).sort("priority", 1)],
            "fields": rules.FIELDS, "operators": rules.OPERATORS, "actions": rules.ACTIONS}


@router.post("/rules", status_code=status.HTTP_201_CREATED)
def create_rule(body: RuleIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return _rule_out(rules.create(db, ctx.uid, body.model_dump()))


@router.patch("/rules/{rid}")
def update_rule(rid: str, body: RulePatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return _rule_out(rules.update(db, ctx.uid, rid, body.model_dump(exclude_unset=True)))


@router.delete("/rules/{rid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rid: str, ctx: Auth, db: Db) -> None:
    rules.delete(db, ctx.uid, rid)


@router.post("/rules/test")
def test_rule(body: RuleIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return rules.dry_run(db, ctx.uid, body.model_dump())


@router.post("/rules/{rid}/apply")
def apply_rule(rid: str, ctx: Auth, db: Db) -> dict[str, int]:
    return {"changed": rules.apply_to_existing(db, ctx.user, rid)}


@router.get("/rules/history")
def rule_history(ctx: Auth, db: Db, rule_id: str | None = None) -> list[dict[str, Any]]:
    return rules.history(db, ctx.uid, rule_id)


# --- Agents & autopilot -----------------------------------------------------------------------------

@router.get("/agents")
def agent_catalog(ctx: Auth, db: Db) -> dict[str, Any]:
    from app.services.users import preferences

    return {"agents": agents.catalog(), "runs": agents.runs(db, ctx.uid, 50), "autopilot": preferences(ctx.user)["autopilot"],
            "policy": "Agents only create notifications and suggestions. They never move money, pay, cancel or contact anyone."}


class RunIn(Strict):
    agents: list[str] | None = Field(default=None, max_length=20)


@router.post("/agents/run")
def run_agents(body: RunIn, ctx: Auth, db: Db) -> list[dict[str, Any]]:
    rate_limit.enforce(f"agents:user:{ctx.uid}", "20/3600")
    return agents.run(db, ctx.user, body.agents, trigger="manual")


@router.get("/proposals")
def proposals(ctx: Auth, db: Db, status_: str | None = Query("pending", alias="status")) -> list[dict[str, Any]]:
    if status_ not in (None, "pending", "approved", "rejected", "expired", "failed", "all"):
        raise AppError("invalid_status", "Unknown status.", 422)
    return agents.list_proposals(db, ctx.uid, None if status_ == "all" else status_)


class ResolveIn(Strict):
    approve: bool


@router.post("/proposals/{pid}")
def resolve(pid: str, body: ResolveIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return agents.resolve(db, ctx.user, pid, body.approve)


# --- Memory -----------------------------------------------------------------------------------

class MemoryIn(Strict):
    text: Annotated[str, StringConstraints(min_length=1, max_length=500, strip_whitespace=True)]
    kind: Literal["fact", "preference", "plan", "reminder"] = "fact"
    pinned: bool = False


class MemoryPatch(Strict):
    text: Annotated[str, StringConstraints(min_length=1, max_length=500, strip_whitespace=True)] | None = None
    kind: Literal["fact", "preference", "plan", "reminder"] | None = None
    pinned: bool | None = None


@router.get("/memories")
def list_memories(ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return memory.list_memories(db, ctx.uid)


@router.post("/memories", status_code=status.HTTP_201_CREATED)
def create_memory(body: MemoryIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return memory.create(db, ctx.uid, body.text, body.kind, body.pinned)


@router.patch("/memories/{mid}")
def update_memory(mid: str, body: MemoryPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return memory.update(db, ctx.uid, mid, body.model_dump(exclude_unset=True))


@router.delete("/memories/{mid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(mid: str, ctx: Auth, db: Db) -> None:
    memory.delete(db, ctx.uid, mid)
