"""Analytics, dashboard, forecasting, health, simulations and insight endpoints (phases 3, 6, 7)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import Auth, Db
from app.core.errors import AppError
from app.services import analytics, briefing, forecast, health, insights, simulate

router = APIRouter(tags=["insights"])
Day = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
Period = Literal["week", "month", "quarter", "year", "last_30", "last_12_months", "custom"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


@router.get("/dashboard")
def dashboard(ctx: Auth, db: Db) -> dict[str, Any]:
    return briefing.dashboard(db, ctx.user)


@router.get("/briefing")
def daily_briefing(ctx: Auth, db: Db) -> dict[str, Any]:
    return {"daily": briefing.daily(db, ctx.user), "weekly": briefing.weekly(db, ctx.user)}


@router.get("/analytics/catalog")
def chart_catalog(ctx: Auth) -> list[dict[str, str]]:
    return analytics.catalog()


@router.get("/analytics")
def charts(ctx: Auth, db: Db, charts: str = Query(..., description="Comma-separated chart ids"), period: Period = "month",
           start: Day | None = None, end: Day | None = None, wallet_id: str | None = None, category_id: str | None = None) -> dict[str, Any]:
    ids = [c.strip() for c in charts.split(",") if c.strip()][:40]
    if period == "custom" and not (start and end):
        raise AppError("dates_required", "Custom periods need a start and end date.", 422)
    c = analytics.build_ctx(db, ctx.user, period, start, end, wallet_id, category_id)
    return {"overview": analytics.overview(c), "charts": analytics.compute(c, ids)}


@router.get("/forecast")
def monthly_forecast(ctx: Auth, db: Db, horizon: int = Query(3, ge=1, le=12)) -> dict[str, Any]:
    return forecast.monthly_forecast(db, ctx.user, horizon)


@router.get("/forecast/cash")
def cash_projection(ctx: Auth, db: Db, days: int = Query(60, ge=7, le=180), buffer_minor: int = Query(0, ge=0)) -> dict[str, Any]:
    return forecast.cash_projection(db, ctx.user, days, buffer_minor)


@router.get("/forecast/month-end")
def month_end(ctx: Auth, db: Db) -> dict[str, Any]:
    return forecast.month_end(db, ctx.user)


@router.get("/health-score")
def health_score(ctx: Auth, db: Db) -> dict[str, Any]:
    result = health.snapshot(db, ctx.user) or health.compute(db, ctx.user)
    return {**result, "history": health.history(db, ctx.uid)}


# --- Simulations ----------------------------------------------------------------------------

class Change(Strict):
    type: Literal["income_change", "income_pause", "expense_change", "new_recurring", "cancel_recurring", "one_time", "rate_change"]
    pct: float | None = Field(default=None, ge=-100, le=1000)
    amount_minor: int | None = Field(default=None, ge=-(10**14), le=10**14)
    months: int | None = Field(default=None, ge=1, le=360)
    start_month: int = Field(default=1, ge=1, le=360)
    month: int | None = Field(default=None, ge=1, le=360)
    category_id: str | None = None
    points: float | None = Field(default=None, ge=-20, le=20)
    amount_months_of_spend: float | None = Field(default=None, ge=0, le=60)


class WhatIfIn(Strict):
    changes: list[Change] = Field(default_factory=list, max_length=20)
    months: int = Field(default=24, ge=1, le=360)
    annual_return_pct: float = Field(default=0.0, ge=-20, le=30)


@router.get("/simulate/twin")
def twin(ctx: Auth, db: Db) -> dict[str, Any]:
    return simulate.twin(db, ctx.user)


@router.post("/simulate/what-if")
def what_if(body: WhatIfIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return simulate.what_if(db, ctx.user, [c.model_dump(exclude_none=True) for c in body.changes], body.months, body.annual_return_pct)


@router.get("/simulate/stress")
def stress(ctx: Auth, db: Db, scenarios: str | None = None) -> dict[str, Any]:
    ids = [s for s in (scenarios or "").split(",") if s] or None
    return {**simulate.stress_test(db, ctx.user, ids), "presets": {k: v["label"] for k, v in simulate.PRESETS.items()}}


@router.get("/simulate/freedom")
def freedom(ctx: Auth, db: Db, annual_return_pct: float = Query(6.0, ge=0, le=20),
            monthly_saving_minor: int | None = Query(None, ge=0)) -> dict[str, Any]:
    return simulate.freedom(db, ctx.user, annual_return_pct, monthly_saving_minor)


class AffordIn(Strict):
    price_minor: int = Field(gt=0, le=10**15)
    monthly_cost_minor: int = Field(default=0, ge=0)


@router.post("/simulate/afford")
def afford(body: AffordIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return simulate.affordability(db, ctx.user, body.price_minor, body.monthly_cost_minor)


class PurchaseIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    price_minor: int = Field(gt=0, le=10**15)
    expected_uses: int | None = Field(default=None, ge=1, le=100000)
    years: int = Field(default=5, ge=1, le=40)
    annual_return_pct: float = Field(default=6.0, ge=0, le=20)
    monthly_cost_minor: int = Field(default=0, ge=0)


@router.post("/simulate/purchase")
def purchase(body: PurchaseIn, ctx: Auth, db: Db) -> dict[str, Any]:
    return simulate.evaluate_purchase(db, ctx.user, body.name, body.price_minor, body.expected_uses, body.years,
                                      body.annual_return_pct, body.monthly_cost_minor)


# --- Insights -------------------------------------------------------------------------------

@router.get("/insights/money-map")
def money_map(ctx: Auth, db: Db, period: Period = "month", start: Day | None = None, end: Day | None = None) -> dict[str, Any]:
    from app.services import txview

    s, e, _, _ = txview.resolve_period(period, start, end)
    return insights.money_map(db, ctx.user, s.isoformat(), e.isoformat())


@router.get("/insights/time-machine")
def time_machine(ctx: Auth, db: Db, on: Day, cut_category_id: str | None = None, cut_pct: float = Query(0, ge=0, le=100)) -> dict[str, Any]:
    return insights.time_machine(db, ctx.user, on, cut_category_id, cut_pct)


@router.get("/insights/leaks")
def leaks(ctx: Auth, db: Db, days: int = Query(90, ge=30, le=365)) -> dict[str, Any]:
    return insights.leaks(db, ctx.user, days)


@router.get("/insights/inflation")
def inflation(ctx: Auth, db: Db) -> dict[str, Any]:
    return insights.inflation(db, ctx.user)


@router.get("/insights/behaviour")
def behaviour(ctx: Auth, db: Db, days: int = Query(180, ge=30, le=730)) -> dict[str, Any]:
    return insights.behaviour(db, ctx.user, days)


@router.get("/insights/timeline")
def timeline(ctx: Auth, db: Db) -> list[dict[str, Any]]:
    return insights.timeline(db, ctx.user)


@router.get("/achievements")
def achievements(ctx: Auth, db: Db) -> dict[str, Any]:
    return insights.achievements(db, ctx.user)
