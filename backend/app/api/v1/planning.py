"""Budgets, goals, subscriptions, debts, recurring items, calendar and wishlist (phase 5 + 7)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import Auth, Client, Db
from app.core.errors import AppError
from app.db.mongo import new_id, utcnow
from app.services import budgets, debts, goals, recurring, simulate, subscriptions

router = APIRouter(tags=["planning"])
Day = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
Name = Annotated[str, StringConstraints(min_length=1, max_length=80, strip_whitespace=True)]
Minor = Annotated[int, Field(gt=0, le=10**15)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _out(doc: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in doc.items() if k not in ("_id", "user_id")}
    out["id"] = doc["_id"]
    return out


# --- Budgets ----------------------------------------------------------------------------------

class BudgetIn(Strict):
    name: Name
    method: Literal["category", "envelope", "zero_based", "fifty_thirty_twenty"] = "category"
    period: Literal["monthly", "weekly"] = "monthly"
    category_ids: list[str] = Field(default_factory=list, max_length=30)
    group: Literal["needs", "wants", "savings"] | None = None
    limit_minor: Minor
    rollover: bool = False
    alert_pct: int = Field(default=80, ge=10, le=100)


class BudgetPatch(Strict):
    name: Name | None = None
    category_ids: list[str] | None = Field(default=None, max_length=30)
    limit_minor: Minor | None = None
    rollover: bool | None = None
    alert_pct: int | None = Field(default=None, ge=10, le=100)
    archived: bool | None = None


@router.get("/budgets")
def budget_status(ctx: Auth, db: Db) -> dict[str, Any]:
    return budgets.budget_status(db, ctx.user)


@router.post("/budgets", status_code=status.HTTP_201_CREATED)
def create_budget(body: BudgetIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return _out(budgets.create(db, ctx.user, body.model_dump()))


@router.patch("/budgets/{bid}")
def update_budget(bid: str, body: BudgetPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return _out(budgets.update(db, ctx.uid, bid, body.model_dump(exclude_unset=True)))


@router.delete("/budgets/{bid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(bid: str, ctx: Auth, db: Db) -> None:
    budgets.delete(db, ctx.uid, bid)


@router.get("/budgets/suggestions")
def budget_suggestions(ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return budgets.suggestions(db, ctx.user)


@router.get("/budgets/{bid}/history")
def budget_history(bid: str, ctx: Auth, db: Db, months: int = Query(6, ge=1, le=24)) -> list[dict[str, Any]]:
    return budgets.history(db, ctx.user, bid, months)


class FiftyIn(Strict):
    monthly_income_minor: Minor | None = None


@router.post("/budgets/fifty-thirty-twenty", status_code=status.HTTP_201_CREATED)
def fifty(body: FiftyIn, ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return [_out(b) for b in budgets.setup_fifty_thirty_twenty(db, ctx.user, body.monthly_income_minor)]


# --- Goals ------------------------------------------------------------------------------------

class GoalIn(Strict):
    name: Name
    kind: Literal[goals.GOAL_KINDS] = "other"  # type: ignore[valid-type]
    target_minor: Minor
    target_date: Day | None = None
    priority: int = Field(default=3, ge=1, le=5)
    wallet_id: str | None = None
    icon: str | None = Field(default=None, max_length=30)


class GoalPatch(Strict):
    name: Name | None = None
    target_minor: Minor | None = None
    target_date: Day | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    archived: bool | None = None
    icon: str | None = Field(default=None, max_length=30)


class ContributionIn(Strict):
    amount_minor: int = Field(ge=-(10**15), le=10**15)
    date: Day | None = None
    note: str | None = Field(default=None, max_length=200)


@router.get("/goals")
def list_goals(ctx: Auth, db: Db) -> dict[str, Any]:
    return goals.list_goals(db, ctx.user)


@router.post("/goals", status_code=status.HTTP_201_CREATED)
def create_goal(body: GoalIn, ctx: Auth, db: Db) -> dict[str, Any]:
    g = goals.create(db, ctx.user, body.model_dump(exclude_none=True))
    return goals.progress(db, ctx.user, g)


@router.patch("/goals/{gid}")
def update_goal(gid: str, body: GoalPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return goals.progress(db, ctx.user, goals.update(db, ctx.uid, gid, body.model_dump(exclude_unset=True)))


@router.delete("/goals/{gid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(gid: str, ctx: Auth, db: Db) -> None:
    goals.delete(db, ctx.uid, gid)


@router.post("/goals/{gid}/contributions", status_code=status.HTTP_201_CREATED)
def contribute(gid: str, body: ContributionIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return goals.contribute(db, ctx.user, gid, body.amount_minor, body.date or date.today().isoformat(), body.note)


@router.get("/goals/{gid}/contributions")
def contributions(gid: str, ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return goals.contributions(db, ctx.uid, gid)


@router.get("/goals/allocation")
def allocation(ctx: Auth, db: Db, monthly_amount_minor: int = Query(..., gt=0)) -> list[dict[str, Any]]:
    return goals.suggest_allocation(db, ctx.user, monthly_amount_minor)


# --- Subscriptions ------------------------------------------------------------------------------

class SubIn(Strict):
    name: Name
    merchant: str | None = Field(default=None, max_length=120)
    amount_minor: Minor
    cadence: Literal["weekly", "monthly", "quarterly", "yearly"]
    next_due: Day | None = None
    category_id: str | None = None
    wallet_id: str | None = None
    trial_ends: Day | None = None
    notes: str | None = Field(default=None, max_length=300)


class SubPatch(Strict):
    name: Name | None = None
    amount_minor: Minor | None = None
    cadence: Literal["weekly", "monthly", "quarterly", "yearly"] | None = None
    next_due: Day | None = None
    status: Literal["active", "paused", "marked_cancelled"] | None = None
    usage: Literal["often", "sometimes", "rarely", "never"] | None = None
    trial_ends: Day | None = None
    notes: str | None = Field(default=None, max_length=300)


@router.get("/subscriptions")
def subs(ctx: Auth, db: Db) -> dict[str, Any]:
    return subscriptions.overview(db, ctx.user)


@router.get("/subscriptions/detected")
def detected(ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return subscriptions.detect(db, ctx.user)


@router.post("/subscriptions", status_code=status.HTTP_201_CREATED)
def create_sub(body: SubIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return _out(subscriptions.create(db, ctx.user, body.model_dump(exclude_none=True)))


@router.patch("/subscriptions/{sid}")
def update_sub(sid: str, body: SubPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return _out(subscriptions.update(db, ctx.uid, sid, body.model_dump(exclude_unset=True)))


@router.delete("/subscriptions/{sid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_sub(sid: str, ctx: Auth, db: Db) -> None:
    subscriptions.delete(db, ctx.uid, sid)


# --- Debts ------------------------------------------------------------------------------------

class DebtIn(Strict):
    name: Name
    kind: Literal[debts.DEBT_KINDS] = "other"  # type: ignore[valid-type]
    principal_minor: Minor
    balance_minor: int | None = Field(default=None, ge=0, le=10**15)
    annual_rate_pct: float = Field(ge=0, le=100)
    min_payment_minor: int = Field(ge=0, le=10**15)
    due_day: int | None = Field(default=None, ge=1, le=31)
    lender: str | None = Field(default=None, max_length=80)
    started_on: Day | None = None


class DebtPatch(Strict):
    name: Name | None = None
    balance_minor: int | None = Field(default=None, ge=0, le=10**15)
    annual_rate_pct: float | None = Field(default=None, ge=0, le=100)
    min_payment_minor: int | None = Field(default=None, ge=0)
    due_day: int | None = Field(default=None, ge=1, le=31)
    lender: str | None = Field(default=None, max_length=80)
    closed: bool | None = None


class PaymentIn(Strict):
    amount_minor: Minor
    date: Day | None = None
    wallet_id: str | None = None


@router.get("/debts")
def debts_overview(ctx: Auth, db: Db, extra_monthly_minor: int = Query(0, ge=0)) -> dict[str, Any]:
    return debts.overview(db, ctx.user, extra_monthly_minor)


@router.post("/debts", status_code=status.HTTP_201_CREATED)
def create_debt(body: DebtIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return _out(debts.create(db, ctx.user, body.model_dump(exclude_none=True)))


@router.patch("/debts/{did}")
def update_debt(did: str, body: DebtPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return _out(debts.update(db, ctx.uid, did, body.model_dump(exclude_unset=True)))


@router.delete("/debts/{did}", status_code=status.HTTP_204_NO_CONTENT)
def delete_debt(did: str, ctx: Auth, db: Db) -> None:
    debts.delete(db, ctx.uid, did)


@router.post("/debts/{did}/payments", status_code=status.HTTP_201_CREATED)
def pay_debt(did: str, body: PaymentIn, ctx: Auth, db: Db, client: Client) -> dict[str, Any]:
    return debts.record_payment(db, ctx.user, did, body.amount_minor, body.date or date.today().isoformat(), body.wallet_id, client)


@router.get("/debts/{did}/schedule")
def debt_schedule(did: str, ctx: Auth, db: Db, extra_monthly_minor: int = Query(0, ge=0), lump_sum_minor: int = Query(0, ge=0)) -> dict[str, Any]:
    d = debts.get(db, ctx.uid, did)
    return {"schedule": debts.schedule(d["balance_minor"], d.get("annual_rate_pct", 0), d.get("min_payment_minor", 0),
                                       extra_monthly_minor, lump_sum_minor),
            "prepayment": debts.prepayment(d, extra_monthly_minor, lump_sum_minor)}


# --- Recurring & calendar -------------------------------------------------------------------------

class RecurringIn(Strict):
    name: Name
    kind: Literal["expense", "income", "transfer"]
    amount_minor: Minor
    wallet_id: str
    to_wallet_id: str | None = None
    to_amount_minor: int | None = Field(default=None, gt=0)
    category_id: str | None = None
    merchant: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    payment_method: str | None = None
    cadence: Literal["daily", "weekly", "monthly", "quarterly", "yearly"]
    interval: int = Field(default=1, ge=1, le=24)
    next_date: Day
    end_date: Day | None = None
    auto_create: bool = False


class RecurringPatch(Strict):
    name: Name | None = None
    amount_minor: Minor | None = None
    next_date: Day | None = None
    end_date: Day | None = None
    auto_create: bool | None = None
    active: bool | None = None
    category_id: str | None = None


@router.get("/recurring")
def list_recurring(ctx: Auth, db: Db) -> dict[str, Any]:
    items = [_out(r) for r in db.recurring.find({"user_id": ctx.uid}).sort("next_date", 1)]
    return {"items": items, "upcoming": recurring.upcoming(db, ctx.uid, 30)}


@router.post("/recurring", status_code=status.HTTP_201_CREATED)
def create_recurring(body: RecurringIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return _out(recurring.create(db, ctx.user, body.model_dump(exclude_none=True)))


@router.patch("/recurring/{rid}")
def update_recurring(rid: str, body: RecurringPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    return _out(recurring.update(db, ctx.uid, rid, body.model_dump(exclude_unset=True)))


@router.delete("/recurring/{rid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recurring(rid: str, ctx: Auth, db: Db) -> None:
    recurring.delete(db, ctx.uid, rid)


@router.post("/recurring/run")
def run_recurring(ctx: Auth, db: Db) -> dict[str, Any]:
    return {"created": recurring.run_due(db, ctx.user)}


@router.get("/calendar")
def calendar(ctx: Auth, db: Db, month: str = Query(..., pattern=r"^\d{4}-\d{2}$")) -> dict[str, Any]:
    return recurring.calendar_month(db, ctx.user, month)


# --- Wishlist (cooling-off) -------------------------------------------------------------------------

class WishIn(Strict):
    name: Name
    price_minor: Minor
    url: Annotated[str, StringConstraints(max_length=500, pattern=r"^https?://")] | None = None
    cooling_days: int = Field(default=30, ge=0, le=365)
    priority: int = Field(default=3, ge=1, le=5)
    expected_uses: int | None = Field(default=None, ge=1)
    notes: str | None = Field(default=None, max_length=300)


class WishPatch(Strict):
    status: Literal["waiting", "bought", "dropped"] | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    price_minor: Minor | None = None
    notes: str | None = Field(default=None, max_length=300)


def _wish(db: Any, user: dict[str, Any], w: dict[str, Any]) -> dict[str, Any]:
    out = _out(w)
    out["ready"] = w["status"] == "waiting" and w["cooling_until"] <= date.today().isoformat()
    return out


@router.get("/wishlist")
def wishlist(ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return [_wish(db, ctx.user, w) for w in db.wishlist.find({"user_id": ctx.uid}).sort("created_at", -1)]


@router.post("/wishlist", status_code=status.HTTP_201_CREATED)
def add_wish(body: WishIn, ctx: Auth, db: Db) -> dict[str, Any]:
    data = body.model_dump(exclude_none=True)
    days = data.pop("cooling_days")
    evaluation = simulate.evaluate_purchase(db, ctx.user, body.name, body.price_minor, body.expected_uses)
    doc = {"_id": new_id(), "user_id": ctx.uid, **data, "status": "waiting",
           "cooling_until": (date.today() + timedelta(days=days)).isoformat(),
           "evaluation": {k: evaluation[k] for k in ("affordability_index", "verdict", "reasons")}, "created_at": utcnow()}
    db.wishlist.insert_one(doc)
    return _wish(db, ctx.user, doc)


@router.patch("/wishlist/{wid}")
def update_wish(wid: str, body: WishPatch, ctx: Auth, db: Db) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    w = db.wishlist.find_one_and_update({"_id": wid, "user_id": ctx.uid}, {"$set": patch}, return_document=True)
    if not w:
        raise AppError("not_found", "Wishlist item not found.", 404)
    return _wish(db, ctx.user, w)


@router.delete("/wishlist/{wid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_wish(wid: str, ctx: Auth, db: Db) -> None:
    db.wishlist.delete_one({"_id": wid, "user_id": ctx.uid})
