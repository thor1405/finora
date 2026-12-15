"""Registry that lets each feature module contribute to the personal data export.

Every phase that adds user-owned data (transactions, budgets, documents...)
registers an exporter here, so "export my data" can never silently miss a table.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pymongo.database import Database

Exporter = Callable[[Database, dict[str, Any]], Any]
_EXPORTERS: dict[str, Exporter] = {}


def register_exporter(section: str) -> Callable[[Exporter], Exporter]:
    def decorator(fn: Exporter) -> Exporter:
        if section in _EXPORTERS:
            raise ValueError(f"Duplicate export section: {section}")
        _EXPORTERS[section] = fn
        return fn

    return decorator


def collect_sections(db: Database, user: dict[str, Any]) -> dict[str, Any]:
    return {name: fn(db, user) for name, fn in sorted(_EXPORTERS.items())}
