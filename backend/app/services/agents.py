"""Multi-agent autopilot.

Nine deterministic agents each watch one aspect of the user's finances and
produce notifications or *proposals*. A proposal changes nothing until the user
approves it, and even then only data inside FINORA changes (a category, a
budget limit, a tracked subscription, a goal earmark). No agent can move
money, pay a bill, cancel a service or contact anyone.

Each run is recorded in ``agent_runs`` (status, duration, output counts, error)
and failed agents are retried once.
"""

from __future__ import annotations

import logging
import statistics
import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.errors import AppError
from app.core.money import Money
from app.db.mongo import new_id, utcnow
from app.services import notifications, txview
from app.services.users import base_currency, preferences

log = logging.getLogger("finora.agents")

AgentFn = Callable[[Database, dict[str, Any]], dict[str, int]]
AGENTS: dict[str, tuple[str, str, AgentFn]] = {}
PROPOSAL_KINDS = ("recategorize", "track_subscription", "adjust_budget", "create_budget", "goal_contribution")


def agent(key: str, name: str, description: str):
    def deco(fn: AgentFn) -> AgentFn:
        AGENTS[key] = (name, description, fn)
        return fn
    return deco


def _fmt(user: dict[str, Any], minor: int) -> str:
    return Money(minor, base_currency(user)).format()


def propose(db: Database, user: dict[str, Any], agent_key: str, kind: str, title: str, detail: str, payload: dict[str, Any],
            dedupe: str) -> bool:
    if kind not in PROPOSAL_KINDS:
        raise ValueError(kind)
    if not preferences(user)["autopilot"].get("allow_agent_proposals", True):
        return False
    doc = {"_id": f"{user['_id']}:{dedupe}", "user_id": user["_id"], "agent": agent_key, "kind": kind, "title": title,
           "detail": detail, "payload": payload, "status": "pending", "created_at": utcnow(),
           "expires_at": utcnow() + timedelta(days=14)}
    try:
        db.proposals.insert_one(doc)
    except DuplicateKeyError:
        return False
    return True


# --- Agents -----------------------------------------------------------------------------------

@agent("budget_guardian", "Budget guardian", "Warns when a budget is close to or over its limit and suggests realistic limits.")
def budget_guardian(db: Database, user: dict[str, Any]) -> dict[str, int]:
    from app.services import budgets

    n = p = 0
    month = date.today().strftime("%Y-%m")
    for b in budgets.budget_status(db, user)["budgets"]:
        if b["status"] in ("over", "warning", "at_risk"):
            sev = "critical" if b["status"] == "over" else "warning"
            msg = {"over": f"You've spent {_fmt(user, b['spent_minor'])} of {_fmt(user, b['available_minor'])}.",
                   "warning": f"{b['used_pct']:.0f}% used with {b['period_end']} still to come.",
                   "at_risk": f"At this pace you'll reach {_fmt(user, b['projected_minor'])} by {b['period_end']}."}[b["status"]]
            n += notifications.notify(db, user["_id"], "budget", f"{b['name']}: {b['status'].replace('_', ' ')}", msg, severity=sev,
                                      link="/budgets", dedupe_key=f"budget:{b['id']}:{b['period_start']}:{b['status']}")
    for s in budgets.suggestions(db, user)[:5]:
        existing = db.budgets.find_one({"user_id": user["_id"], "category_ids": s["category_id"], "archived": {"$ne": True}})
        if existing:
            hist = budgets.history(db, user, existing["_id"], 3)
            if len(hist) == 3 and all(h["spent_minor"] > h["limit_minor"] for h in hist):
                p += propose(db, user, "budget_guardian", "adjust_budget", f"Raise “{existing['name']}” to {_fmt(user, s['suggested_limit_minor'])}?",
                             "You've gone over this budget three months running. A realistic limit is easier to keep.",
                             {"budget_id": existing["_id"], "limit_minor": s["suggested_limit_minor"]}, f"adjust:{existing['_id']}:{month}")
        elif s["median_minor"] > 0:
            p += propose(db, user, "budget_guardian", "create_budget", f"Create a {s['name']} budget of {_fmt(user, s['suggested_limit_minor'])}?",
                         s["basis"], {"name": s["name"], "category_ids": [s["category_id"]] if s["category_id"] else [],
                                      "limit_minor": s["suggested_limit_minor"]}, f"create:{s['category_id']}")
    return {"notifications": n, "proposals": p}


@agent("bill_watcher", "Bill watcher", "Reminds you about bills, renewals and loan payments due in the next three days.")
def bill_watcher(db: Database, user: dict[str, Any]) -> dict[str, int]:
    from app.services import recurring

    n = 0
    today = date.today()
    soon = (today + timedelta(days=3)).isoformat()
    month = recurring.calendar_month(db, user, today.strftime("%Y-%m"))["events"]
    if soon[:7] != today.strftime("%Y-%m"):
        month += recurring.calendar_month(db, user, soon[:7])["events"]
    for e in month:
        if today.isoformat() <= e["date"] <= soon and e["type"] in ("recurring", "subscription", "debt") and e.get("kind") != "income":
            amt = f" ({_fmt(user, e['amount_minor'])})" if e.get("amount_minor") else ""
            n += notifications.notify(db, user["_id"], "bill", f"Due {e['date']}: {e['title']}{amt}", "Make sure the money is there.",
                                      link="/calendar", dedupe_key=f"bill:{e['type']}:{e['title']}:{e['date']}")
    return {"notifications": n, "proposals": 0}


@agent("subscription_auditor", "Subscription auditor", "Finds repeating charges you aren't tracking and price increases.")
def subscription_auditor(db: Database, user: dict[str, Any]) -> dict[str, int]:
    from app.services import subscriptions

    p = n = 0
    for d in subscriptions.detect(db, user):
        if not d["tracked"] and not d["possibly_ended"] and d["confidence"] >= 0.5:
            p += propose(db, user, "subscription_auditor", "track_subscription",
                         f"Track {d['name']} as a {d['cadence']} subscription?",
                         f"Charged {d['occurrences']} times, about {_fmt(user, d['amount_minor'])} each ({_fmt(user, d['annual_cost_minor'])} a year).",
                         {"name": d["name"], "merchant": d["name"], "amount_minor": d["amount_minor"], "cadence": d["cadence"],
                          "next_due": d["next_expected"], "category_id": d["category_id"], "wallet_id": d["wallet_id"]},
                         f"sub:{d['merchant_key']}")
        if d["tracked"] and d["price_change_minor"] > 0:
            n += notifications.notify(db, user["_id"], "subscription", f"{d['name']} costs more now",
                                      f"Last charge was {_fmt(user, d['price_change_minor'])} higher than before.", severity="warning",
                                      link="/subscriptions", dedupe_key=f"subprice:{d['merchant_key']}:{d['last_charged']}")
    for s in subscriptions.overview(db, user)["subscriptions"]:
        if s["charged_after_cancel"]:
            n += notifications.notify(db, user["_id"], "subscription", f"{s['name']} charged after you marked it cancelled",
                                      f"A charge appeared on {s['charged_after_cancel']}. Check with the provider.", severity="critical",
                                      link="/subscriptions", dedupe_key=f"subcancel:{s['id']}:{s['charged_after_cancel']}")
    return {"notifications": n, "proposals": p}


@agent("cash_flow_sentinel", "Cash-flow sentinel", "Projects your cash for 30 days and warns before a shortfall.")
def cash_flow_sentinel(db: Database, user: dict[str, Any]) -> dict[str, int]:
    from app.services import forecast

    if not preferences(user)["autopilot"].get("cash_shortage_alerts", True):
        return {"notifications": 0, "proposals": 0}
    proj = forecast.cash_projection(db, user, days=30)
    n = 0
    if proj["shortage_date"]:
        n += notifications.notify(db, user["_id"], "cash_flow", f"Cash may run short around {proj['shortage_date']}",
                                  f"Projected low point: {_fmt(user, proj['lowest_balance_minor'])} on {proj['lowest_on']}. This is an estimate.",
                                  severity="critical", link="/forecast", dedupe_key=f"shortage:{proj['shortage_date'][:7]}")
    return {"notifications": n, "proposals": 0}


@agent("goal_coach", "Goal coach", "Checks whether goals are on track and suggests a monthly earmark.")
def goal_coach(db: Database, user: dict[str, Any]) -> dict[str, int]:
    from app.services import goals

    p = 0
    month = date.today().strftime("%Y-%m")
    for g in goals.list_goals(db, user)["goals"]:
        if g["status"] in ("behind", "not_started") and g["required_monthly_minor"]:
            p += propose(db, user, "goal_coach", "goal_contribution", f"Set aside {_fmt(user, g['required_monthly_minor'])} for “{g['name']}”?",
                         "This records an earmark towards the goal. Move the actual money yourself if it's kept elsewhere.",
                         {"goal_id": g["id"], "amount_minor": g["required_monthly_minor"]}, f"goal:{g['id']}:{month}")
    return {"notifications": 0, "proposals": p}


@agent("anomaly_detector", "Anomaly detector", "Flags expenses far larger than usual for their category.")
def anomaly_detector(db: Database, user: dict[str, Any]) -> dict[str, int]:
    uid = user["_id"]
    since = (date.today() - timedelta(days=180)).isoformat()
    flows = txview.load(db, uid, since, date.today().isoformat(), kinds=("expense",))
    by_cat: dict[str | None, list[int]] = {}
    for r in flows.rows:
        by_cat.setdefault(r["category_id"], []).append(r["base"])
    recent = (date.today() - timedelta(days=3)).isoformat()
    n = 0
    for r in flows.rows:
        vals = by_cat.get(r["category_id"], [])
        if r["date"] < recent or len(vals) < 8:
            continue
        others = [v for v in vals if v != r["base"]] or vals
        med = statistics.median(others)
        mad = statistics.median([abs(v - med) for v in others]) or max(med * 0.25, 1)
        if r["base"] > med + 6 * mad and r["base"] > med * 3:
            n += notifications.notify(db, uid, "anomaly", f"Unusually large: {r['merchant'] or r['description'] or 'expense'}",
                                      f"{_fmt(user, r['base'])} vs a typical {_fmt(user, round(med))} in {flows.category_name(r['category_id'])}.",
                                      severity="warning", link=f"/transactions?id={r['id']}", dedupe_key=f"anomaly:{r['id']}")
    return {"notifications": n, "proposals": 0}


@agent("categorization_assistant", "Categorisation assistant", "Suggests categories for uncategorised or 'Other' transactions.")
def categorization_assistant(db: Database, user: dict[str, Any]) -> dict[str, int]:
    from app.services.categorize import Categorizer

    uid = user["_id"]
    cat = Categorizer(db, uid)
    other_ids = [c["_id"] for c in cat.categories if c["name"] in ("Other expense", "Other income")]
    p = 0
    for t in db.transactions.find({"user_id": uid, "kind": {"$in": ["expense", "income"]},
                                   "$or": [{"category_id": None}, {"category_id": {"$in": other_ids}}]}, {"notes": 0}).sort("date", -1).limit(30):
        s = cat.suggest(f"{t.get('description') or ''} {t.get('merchant') or ''}", t["kind"], t.get("merchant"))
        if s and s["confidence"] >= 0.7 and s["category_id"] != t.get("category_id"):
            p += propose(db, user, "categorization_assistant", "recategorize", f"Move “{t.get('description') or t.get('merchant')}” to {s['name']}?",
                         s["reason"], {"transaction_id": t["_id"], "category_id": s["category_id"]}, f"recat:{t['_id']}")
    return {"notifications": 0, "proposals": p}


@agent("savings_optimizer", "Savings optimiser", "Looks for money leaks: small frequent spends, fees and unused subscriptions.")
def savings_optimizer(db: Database, user: dict[str, Any]) -> dict[str, int]:
    from app.services import insights

    res = insights.leaks(db, user)
    n = 0
    month = date.today().strftime("%Y-%m")
    for f in res["findings"][:3]:
        if f.get("yearly_minor", 0) > 0:
            n += notifications.notify(db, user["_id"], "leak", f["title"], f"{f['detail']} About {_fmt(user, f['yearly_minor'])} a year.",
                                      link="/insights/leaks", dedupe_key=f"leak:{f['type']}:{f['title']}:{month}")
    return {"notifications": n, "proposals": 0}


@agent("briefing_agent", "Briefing agent", "Writes your daily briefing, weekly review and monthly summary.")
def briefing_agent(db: Database, user: dict[str, Any]) -> dict[str, int]:
    from app.services import briefing

    prefs = preferences(user)["autopilot"]
    n = 0
    today = date.today()
    if prefs.get("daily_briefing", True):
        b = briefing.daily(db, user)
        n += notifications.notify(db, user["_id"], "briefing", b["title"], " ".join(b["lines"][:4]), link="/dashboard",
                                  dedupe_key=f"daily:{today.isoformat()}")
    if prefs.get("weekly_review", True) and today.weekday() == 0:
        b = briefing.weekly(db, user)
        n += notifications.notify(db, user["_id"], "review", b["title"], " ".join(b["lines"][:4]), link="/analytics",
                                  dedupe_key=f"weekly:{today.isoformat()}")
    if prefs.get("monthly_report", True) and today.day == 1:
        n += notifications.notify(db, user["_id"], "report", "Your monthly report is ready", "Download it from Reports.", link="/reports",
                                  dedupe_key=f"monthly:{today.strftime('%Y-%m')}")
    return {"notifications": n, "proposals": 0}


# --- Orchestration ------------------------------------------------------------------------------

def catalog() -> list[dict[str, str]]:
    return [{"key": k, "name": v[0], "description": v[1]} for k, v in AGENTS.items()]


def run(db: Database, user: dict[str, Any], keys: list[str] | None = None, trigger: str = "manual") -> list[dict[str, Any]]:
    results = []
    for key in keys or list(AGENTS):
        if key not in AGENTS:
            raise AppError("unknown_agent", f"Unknown agent '{key}'.", 404)
        name, _, fn = AGENTS[key]
        started = time.perf_counter()
        attempts, output, error = 0, None, None
        while attempts < 2 and output is None:
            attempts += 1
            try:
                output = fn(db, user)
            except Exception as exc:  # noqa: BLE001 - recorded and retried
                log.exception("Agent %s failed (attempt %s)", key, attempts)
                error = f"{type(exc).__name__}: {str(exc)[:200]}"
        doc = {"_id": new_id(), "user_id": user["_id"], "agent": key, "trigger": trigger, "attempts": attempts,
               "status": "ok" if output is not None else "failed", "output": output or {}, "error": None if output is not None else error,
               "duration_ms": round((time.perf_counter() - started) * 1000), "created_at": utcnow()}
        db.agent_runs.insert_one(doc)
        results.append({"agent": key, "name": name, "status": doc["status"], "output": doc["output"], "error": doc["error"],
                        "duration_ms": doc["duration_ms"]})
    return results


def runs(db: Database, uid: str, limit: int = 100) -> list[dict[str, Any]]:
    return [{"id": r["_id"], "agent": r["agent"], "trigger": r["trigger"], "status": r["status"], "output": r["output"],
             "error": r.get("error"), "attempts": r.get("attempts", 1), "duration_ms": r["duration_ms"], "created_at": r["created_at"]}
            for r in db.agent_runs.find({"user_id": uid}).sort("created_at", -1).limit(limit)]


def list_proposals(db: Database, uid: str, status: str | None = "pending") -> list[dict[str, Any]]:
    now = utcnow()
    db.proposals.update_many({"user_id": uid, "status": "pending", "expires_at": {"$lt": now}}, {"$set": {"status": "expired"}})
    f: dict[str, Any] = {"user_id": uid}
    if status:
        f["status"] = status
    return [{"id": p["_id"], "agent": p["agent"], "kind": p["kind"], "title": p["title"], "detail": p["detail"], "payload": p["payload"],
             "status": p["status"], "created_at": p["created_at"], "resolved_at": p.get("resolved_at")}
            for p in db.proposals.find(f).sort("created_at", -1).limit(100)]


def resolve(db: Database, user: dict[str, Any], pid: str, approve: bool) -> dict[str, Any]:
    """Approve or reject a proposal. Approval applies the internal change described by the proposal."""
    from app.services import budgets, goals, ledger, subscriptions

    uid = user["_id"]
    p = db.proposals.find_one_and_update({"_id": pid, "user_id": uid, "status": "pending"},
                                         {"$set": {"status": "applying" if approve else "rejected", "resolved_at": utcnow()}})
    if not p:
        raise AppError("not_found", "That suggestion isn't pending any more.", 404)
    if not approve:
        return {"id": pid, "status": "rejected"}
    pl = p["payload"]
    try:
        if p["kind"] == "recategorize":
            t = ledger.get_transaction(db, uid, pl["transaction_id"])
            ledger.update_transaction(db, user, t["_id"], {"category_id": pl["category_id"]}, expected_version=t["version"])
        elif p["kind"] == "track_subscription":
            subscriptions.create(db, user, {k: v for k, v in pl.items() if v is not None})
        elif p["kind"] == "adjust_budget":
            budgets.update(db, uid, pl["budget_id"], {"limit_minor": pl["limit_minor"]})
        elif p["kind"] == "create_budget":
            budgets.create(db, user, pl)
        elif p["kind"] == "goal_contribution":
            goals.contribute(db, user, pl["goal_id"], pl["amount_minor"], date.today().isoformat(), "Approved suggestion")
    except AppError:
        db.proposals.update_one({"_id": pid}, {"$set": {"status": "failed"}})
        raise
    db.proposals.update_one({"_id": pid}, {"$set": {"status": "approved"}})
    return {"id": pid, "status": "approved"}
