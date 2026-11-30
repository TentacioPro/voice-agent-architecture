"""Exactly one draft per call through a reconnect and the 10 s grace window (fake clock).

Bug caught: drafts live in a per-session dict and the room closes on disconnect, so a reconnect after
6 s starts a second draft or loses the first; there is no grace window, and repeated disconnect events
or sweeps finalize the same draft more than once.
"""

from __future__ import annotations

import pytest

from voice_runtime.workflow.civic.session import GrievanceSession

from .conftest import fill_until_confirm, say

pytestmark = pytest.mark.layer3

CALL = "call-lifecycle"
OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


def test_reconnect_after_6s_resumes_the_same_draft(new_session, store, lifecycle, clock):
    first = new_session(CALL)
    before = say(first, OPENING)
    assert before.draft_id is not None

    lifecycle.on_disconnect(CALL)
    assert first.snapshot().lifecycle.state == "grace"
    clock.advance(6.0)
    lifecycle.on_reconnect(CALL)

    resumed = GrievanceSession(CALL, store=store)  # a new worker picks the call up
    after = resumed.snapshot()
    assert after.draft_id == before.draft_id
    assert after.revision == before.revision
    assert after.fields["location_spoken"].value == before.fields["location_spoken"].value
    assert after.lifecycle.state == "active"

    clock.advance(10.0)  # past the original deadline: the reconnect cancelled finalization
    assert lifecycle.sweep() == []
    assert store.count_drafts(CALL) == 1
    assert store.finalizations(before.draft_id) == []


def test_grace_window_finalizes_exactly_once_after_10s(new_session, store, lifecycle, clock):
    snap = say(new_session(CALL), OPENING)

    lifecycle.on_disconnect(CALL)
    clock.advance(5.0)
    lifecycle.on_disconnect(CALL)  # a repeated event must not extend or duplicate anything
    clock.advance(4.9)
    assert lifecycle.sweep() == []

    clock.advance(0.1)
    assert lifecycle.sweep() == [snap.draft_id]
    lifecycle.on_disconnect(CALL)
    clock.advance(30.0)
    assert lifecycle.sweep() == []

    assert store.count_drafts(CALL) == 1
    assert [f.outcome for f in store.finalizations(snap.draft_id)] == ["incomplete"]


def test_end_call_finalizes_immediately_and_once(new_session, store, lifecycle, clock):
    s = new_session(CALL)
    snap = fill_until_confirm(s)
    s.confirm(snap.revision, source="spoken")
    sealed = s.confirm(snap.revision, source="screen")
    assert sealed.confirmation.sealed

    lifecycle.end_call(CALL)
    lifecycle.end_call(CALL)
    lifecycle.on_disconnect(CALL)
    clock.advance(11.0)
    assert lifecycle.sweep() == []

    assert [f.outcome for f in store.finalizations(sealed.draft_id)] == ["ready_for_review"]
    assert s.snapshot().lifecycle.state == "finalized"


def test_repeated_sessions_for_one_call_share_one_draft(new_session, store):
    a = say(new_session(CALL), OPENING)
    b = new_session(CALL).snapshot()
    assert a.draft_id == b.draft_id
    assert store.count_drafts(CALL) == 1
