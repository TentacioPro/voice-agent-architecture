"""Retention per data class (D030): the policy is data in `retention.yaml`, the purge applies it.

The purge deletes each class's rows older than its window, by the time each row was written. It touches only
the Studio store's replay tables; drafts live in the Layer 3 store and the audit log has its own window, so a
replay purge never removes either. Pilot audio, uploads, and raw transcripts have no store yet.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from voice_runtime.studio_platform.studio.db import DB

POLICY = Path(__file__).with_name("retention.yaml")
DAY = 86400.0
# The Studio tables each class owns, with the column holding when the row was written.
TABLES = {"replay": (("call_events", "at"), ("turns", "at"), ("replays", "at"))}


def load_policy(path: Path = POLICY) -> dict[str, dict[str, Any]]:
    """Data class -> its rule (at least `days`). Empty when no policy file exists."""
    if not path.exists():
        return {}
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("classes", {})


def purge(db: DB, now: float, policy: dict[str, dict[str, Any]] | None = None, *, dry_run: bool = False) -> dict[str, int]:
    """Delete what each data class's window has expired; returns rows deleted (or, dry run, due) per table."""
    policy = load_policy() if policy is None else policy
    deleted: dict[str, int] = {}
    for cls, tables in TABLES.items():
        rule = policy.get(cls)
        if not rule or int(rule.get("days", 0)) <= 0:
            continue
        cutoff = now - int(rule["days"]) * DAY
        for table, column in tables:
            deleted[table] = (db.one(f"SELECT COUNT(*) n FROM {table} WHERE {column} < ?", (cutoff,))["n"] if dry_run
                              else db.x(f"DELETE FROM {table} WHERE {column} < ?", (cutoff,)))
    return deleted
