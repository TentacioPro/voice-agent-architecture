"""Confirmation is bound to the draft revision; a correction invalidates it.

Bugs caught: a late reading against an older revision is applied (the caller said Wednesday, the old
Tuesday reading lands); a confirmation given for an earlier revision still counts after a correction;
two screen taps seal a draft the caller never confirmed aloud.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.workflow.civic.session import NotReady, StaleRevision, TurnEvidence

from .conftest import fill_until_confirm, say

pytestmark = pytest.mark.layer3

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


def ready(new_session):
    s = new_session("call-confirm")
    say(s, OPENING)
    return s, fill_until_confirm(s)


def test_spoken_then_screen_on_one_revision_seals(new_session):
    s, snap = ready(new_session)
    one = s.confirm(snap.revision, source="spoken")
    assert not one.confirmation.sealed
    two = s.confirm(snap.revision, source="screen")
    assert two.confirmation.sealed
    assert two.next_goal.kind == "closing"
    assert all(f.status == "confirmed" for f in two.fields.values() if f.status != "missing")


def test_two_spoken_confirmations_seal(new_session):
    s, snap = ready(new_session)
    s.confirm(snap.revision, source="spoken")
    assert s.confirm(snap.revision, source="spoken").confirmation.sealed


def test_two_screen_confirmations_on_one_revision_never_seal(new_session):
    s, snap = ready(new_session)
    s.confirm(snap.revision, source="screen")
    twice = s.confirm(snap.revision, source="screen")
    assert not twice.confirmation.sealed
    assert twice.confirmation.screen == 1
    assert s.confirm(snap.revision, source="spoken").confirmation.sealed


def test_correction_invalidates_the_confirmation(new_session):
    s, snap = ready(new_session)
    s.confirm(snap.revision, source="spoken")

    corrected = say(s, "illa, Peelamedu-la", location="Coimbatore Peelamedu 2nd street")
    assert corrected.revision > snap.revision
    assert corrected.confirmation.spoken == 0 and corrected.confirmation.screen == 0
    assert not corrected.confirmation.sealed

    with pytest.raises(StaleRevision):
        s.confirm(snap.revision, source="spoken")
    assert not s.snapshot().confirmation.sealed


def test_late_reading_against_an_old_revision_is_rejected(new_session):
    s, snap = ready(new_session)
    old = snap.revision
    say(s, "illa, Peelamedu-la", location="Coimbatore Peelamedu 2nd street")
    late = TurnEvidence(text="Gandhipuram", slot_readings={"location": "Coimbatore Gandhipuram 3rd street"})
    with pytest.raises(StaleRevision):
        asyncio.run(s.apply(late, expected_revision=old))
    assert "Peelamedu" in s.snapshot().fields["location"].value


def test_confirm_before_the_confirm_step_is_refused(new_session):
    s = new_session("call-early")
    snap = say(s, OPENING)
    assert snap.next_goal.kind != "confirm"
    with pytest.raises(NotReady):
        s.confirm(snap.revision, source="spoken")
