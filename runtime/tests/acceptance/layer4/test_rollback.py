"""Rollback is the only emergency lever (D029, D031).

Operations restores the last known-good approved version, gives a reason, and the audit log records who,
why, and which versions. Active calls keep their pins. Bugs caught: anyone but Operations rolling back;
a rollback with no reason; rollback to a revision that never passed the gate; an audit row with no
reason or versions; a rollback reaching into a live call.
"""

from __future__ import annotations

import pytest

from .conftest import AGENT, headers

pytestmark = pytest.mark.layer4


def rollback(studio, person: str, **body):
    return studio.client.post(f"/v1/agents/{AGENT}/rollback", headers=headers(person), json=body)


def published(studio) -> int:
    return studio.client.get(f"/v1/agents/{AGENT}", headers=headers("kumar")).json()["published_revision"]


@pytest.mark.parametrize("person", ["asha", "ravi", "devi", "meena"])
def test_only_operations_can_roll_back(studio, person):
    good = studio.approved_revision()
    studio.approved_revision()
    r = rollback(studio, person, revision=good, reason="safety regression")
    assert r.status_code == 403, r.text


def test_a_rollback_needs_a_reason(studio):
    good = studio.approved_revision()
    studio.approved_revision()
    assert rollback(studio, "kumar", revision=good).status_code == 422
    assert rollback(studio, "kumar", revision=good, reason="  ").status_code == 422


def test_rollback_restores_the_last_known_good_version_by_default(studio):
    good = studio.approved_revision()
    bad = studio.approved_revision()
    assert published(studio) == bad
    r = rollback(studio, "kumar", reason="missed emergency in pilot")
    assert r.status_code == 200, r.text
    assert published(studio) == good


def test_rollback_only_reaches_a_version_that_passed_the_gate(studio):
    studio.approved_revision()
    unapproved = studio.revision("devi")
    r = rollback(studio, "kumar", revision=unapproved, reason="try it")
    assert r.status_code == 409, r.text


def test_the_audit_log_records_who_why_and_which_versions(studio):
    good = studio.approved_revision()
    bad = studio.approved_revision()
    assert rollback(studio, "kumar", reason="false filing claim reported").status_code == 200
    row = next(a for a in studio.audit() if a["action"] == "rollback")
    assert row["actor"] == "kumar" and row["role"] == "operations"
    detail = row["detail"]
    assert detail["reason"] == "false filing claim reported"
    assert (detail["from_revision"], detail["to_revision"]) == (bad, good)
    assert detail["from_pins"]["definition"]["revision"] == bad
    assert detail["to_pins"]["definition"]["revision"] == good


def test_rollback_keeps_live_calls_on_their_pins(studio):
    studio.approved_revision()
    bad = studio.approved_revision()
    call = studio.live_call()
    before = studio.snapshot(call["call_id"])
    assert before["revision"] == bad
    assert rollback(studio, "kumar", reason="regression").status_code == 200
    assert studio.snapshot(call["call_id"]) == before
