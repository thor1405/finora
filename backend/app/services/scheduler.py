"""Background autopilot loop.

Runs inside the API process (one asyncio task). A short-lived lock document in
MongoDB makes sure only one API instance does the work when several run.
Per user it: posts due recurring transactions, runs the agents (if autopilot
is on), and stores a monthly health snapshot. Once a day it refreshes
reference FX rates (if a provider is configured) and applies retention.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
from datetime import date, timedelta
from typing import Any

from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.core.config import get_settings
from app.db.mongo import get_database, utcnow

log = logging.getLogger("finora.scheduler")
OWNER = f"{socket.gethostname()}:{os.getpid()}"


def acquire(db: Database, name: str, ttl_seconds: int) -> bool:
    now = utcnow()
    try:
        res = db["_locks"].find_one_and_update(
            {"_id": name, "$or": [{"expires_at": {"$lt": now}}, {"owner": OWNER}]},
            {"$set": {"owner": OWNER, "expires_at": now + timedelta(seconds=ttl_seconds)}},
            upsert=True,
        )
    except DuplicateKeyError:
        return False
    return res is None or res.get("owner") == OWNER or res.get("expires_at") < now


def tick(db: Database, today: date | None = None) -> dict[str, Any]:
    from app.services import agents, audit, fx, health, recurring
    from app.services.users import preferences

    today = today or date.today()
    stats = {"users": 0, "recurring_created": 0, "agent_runs": 0, "errors": 0}
    marker = db["_locks"].find_one({"_id": "daily"}) or {}
    daily_due = marker.get("last_day") != today.isoformat()
    for user in db.users.find({}):
        stats["users"] += 1
        try:
            stats["recurring_created"] += len(recurring.run_due(db, user, today))
            prefs = preferences(user)
            last = (user.get("autopilot_state") or {}).get("last_agents_day")
            if prefs["autopilot"].get("enabled") and last != today.isoformat():
                stats["agent_runs"] += len(agents.run(db, user, trigger="schedule"))
                db.users.update_one({"_id": user["_id"]}, {"$set": {"autopilot_state.last_agents_day": today.isoformat()}})
            if daily_due:
                health.snapshot(db, user)
        except Exception:  # noqa: BLE001 - one user's failure must not stop the others
            stats["errors"] += 1
            log.exception("Scheduler failed for a user")
    if daily_due:
        settings = get_settings()
        if settings.fx_provider_url:
            for base in db.users.distinct("preferences.base_currency") or ["INR"]:
                try:
                    fx.refresh_reference_rates(db, base)
                except Exception:  # noqa: BLE001
                    log.warning("FX refresh failed for %s", base)
        audit.purge_expired(db, settings.audit_log_retention_days)
        cutoff = utcnow() - timedelta(days=settings.revoked_session_retention_days)
        db.sessions.delete_many({"$or": [{"revoked_at": {"$lt": cutoff}}, {"expires_at": {"$lt": cutoff}}]})
        db["_locks"].update_one({"_id": "daily"}, {"$set": {"last_day": today.isoformat()}}, upsert=True)
    return stats


class Scheduler:
    def __init__(self, interval_seconds: int) -> None:
        self.interval = max(60, interval_seconds)
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="finora-scheduler")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            await asyncio.wait([self._task], timeout=10)

    async def _loop(self) -> None:
        await asyncio.sleep(5)
        while not self._stop.is_set():
            try:
                db = get_database()
                if await asyncio.to_thread(acquire, db, "scheduler", self.interval):
                    stats = await asyncio.to_thread(tick, db)
                    log.info("Scheduler tick: %s", stats)
            except Exception:  # noqa: BLE001
                log.exception("Scheduler tick failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval)
            except TimeoutError:
                pass
