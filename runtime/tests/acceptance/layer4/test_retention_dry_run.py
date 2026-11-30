"""A retention dry run (D030) reports what a purge would delete and deletes nothing.

Bug caught: a dry run that returns nothing, so Operations cannot see what a purge would remove before running it.
"""

from __future__ import annotations

import pytest

from voice_runtime.studio_platform.studio.db import DB
from voice_runtime.studio_platform.studio.retention import load_policy, purge

pytestmark = pytest.mark.layer4

DAY = 86400.0


def add_call(db: DB, call_id: str, at: float) -> None:
    db.x("INSERT INTO calls(id, agent_id, revision, snapshot, room, created_at) VALUES (?,?,?,?,?,?)",
         (call_id, "civic-grievance", 1, "{}", f"room_{call_id}", at))
    db.x("INSERT INTO turns(call_id, n, user_text, at) VALUES (?,?,?,?)", (call_id, 1, "redacted text", at))
    db.x("INSERT INTO call_events(call_id, seq, kind, at, data) VALUES (?,?,?,?,?)", (call_id, 1, "message", at, "{}"))
    db.x("INSERT INTO replays(id, call_id, agent_id, revision, report, at) VALUES (?,?,?,?,?,?)",
         (f"rpl_{call_id}", call_id, "civic-grievance", 1, "{}", at))


def test_a_dry_run_counts_expired_rows_and_keeps_them(tmp_path):
    policy = load_policy()
    window = policy["replay"]["days"] * DAY
    now = 10_000_000.0
    db = DB(str(tmp_path / "studio.db"))
    add_call(db, "old", now - window - DAY)
    add_call(db, "young", now - window + DAY)

    due = purge(db, now, policy, dry_run=True)

    assert due == {"call_events": 1, "turns": 1, "replays": 1}
    for table in ("turns", "call_events", "replays"):
        assert len(db.q(f"SELECT call_id FROM {table}")) == 2, f"the dry run deleted from {table}"
