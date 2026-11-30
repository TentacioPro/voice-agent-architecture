"""Retention per data class (D030).

Windows are read from the retention policy data, never written here as literals. Bugs caught: no policy;
a data class with no rule; replay traces kept past their window; a purge that removes young replay,
audit rows, or drafts.
"""

from __future__ import annotations

import json

import pytest

from voice_runtime.studio_platform.studio.db import DB
from voice_runtime.studio_platform.studio.retention import load_policy, purge

pytestmark = pytest.mark.layer4

CLASSES = ("replay", "pilot_audio", "drafts", "uploads", "transcripts", "audit")
DAY = 86400.0


def test_the_policy_declares_every_data_class():
    policy = load_policy()
    assert policy, "no retention policy exists"
    for name in CLASSES:
        assert name in policy, f"no retention rule for {name}"
        assert isinstance(policy[name].get("days"), int) and policy[name]["days"] > 0
    assert policy["pilot_audio"]["days"] <= policy["replay"]["days"]


def add_call(db: DB, call_id: str, at: float) -> None:
    db.x("INSERT INTO calls(id, agent_id, revision, snapshot, room, created_at) VALUES (?,?,?,?,?,?)",
         (call_id, "civic-grievance", 1, "{}", f"room_{call_id}", at))
    db.x("INSERT INTO turns(call_id, n, user_text, at) VALUES (?,?,?,?)", (call_id, 1, "redacted text", at))
    db.x("INSERT INTO call_events(call_id, seq, kind, at, data) VALUES (?,?,?,?,?)", (call_id, 1, "message", at, "{}"))
    db.x("INSERT INTO replays(id, call_id, agent_id, revision, report, at) VALUES (?,?,?,?,?,?)",
         (f"rpl_{call_id}", call_id, "civic-grievance", 1, json.dumps({}), at))


def test_purge_removes_replay_past_its_window_and_keeps_the_rest(tmp_path):
    policy = load_policy()
    assert "replay" in policy, "no retention rule for replay"
    window = policy["replay"]["days"] * DAY
    now = 10_000_000.0
    db = DB(str(tmp_path / "studio.db"))
    add_call(db, "old", now - window - DAY)
    add_call(db, "young", now - window + DAY)
    db.audit("kumar", "operations", "rollback", "civic-grievance@1", {"reason": "x"})
    db.x("UPDATE audit SET at=?", (now - window - DAY,))

    purge(db, now, policy)

    for table in ("turns", "call_events", "replays"):
        kept = {r["call_id"] for r in db.q(f"SELECT call_id FROM {table}")}
        assert kept == {"young"}, f"{table} after purge: {kept}"
    assert len(db.q("SELECT id FROM audit")) == 1, "the replay purge removed audit rows"
