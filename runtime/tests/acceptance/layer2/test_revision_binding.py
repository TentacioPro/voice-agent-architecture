"""Every confirmation, and every reopen of a sealed draft, uses only a value read in the current turn and tied to the
current context revision. A value from an earlier LLM reading is never used.

Bugs caught: a reading computed against revision r lands after the draft moved to r+1; a screen tap made against
an old read-back counts toward the new one; a pending reading from an abandoned turn rides along with a later
correction and reopens a sealed draft; a seal is announced that the session did not record.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.turn.providers import CallerTurn
from voice_runtime.workflow.civic.session import TurnEvidence

from .conftest import FILL, fill, seal, seal_word
from .fakes import FakeReader, FakeWorder, wait_for

pytestmark = pytest.mark.layer2


def test_a_reading_for_an_older_revision_is_never_used(make):
    async def go():
        h = make(reader=FakeReader([{"location_landmark": "near the water tank"}], delay_s=0.2))
        snap = await fill(h.session, until="llm")
        t = asyncio.create_task(h.runner.run_turn(CallerTurn("water tank pakkathula")))
        await wait_for(lambda: len(h.reader.calls) == 1, what="the reading to start")
        moved = await h.session.apply(TurnEvidence("", slot_readings={"ward": "12"}), expected_revision=snap.revision)
        assert moved.revision == snap.revision + 1
        out = await t
        now = h.session.snapshot()
        assert now.fields["location_landmark"].value != "near the water tank", "a reading for an old revision was used"
        assert out.source != "none" and out.revision == now.revision, "the turn did not finish on the current revision"

    asyncio.run(go())


def test_a_spoken_confirmation_counts_for_the_revision_read_this_turn(make):
    async def go():
        h = make()
        snap = await fill(h.session)
        out = await h.runner.run_turn(CallerTurn(seal_word(h.session)))
        now = h.session.snapshot()
        assert now.confirmation.revision == snap.revision and now.confirmation.spoken == 1
        assert out.revision == snap.revision
        seals = [e for e in h.trace.events if e.name == "seal"]
        assert seals and seals[-1].revision == snap.revision, "the confirmation is not traced with its revision"

    asyncio.run(go())


def test_a_screen_tap_for_an_old_read_back_never_counts(make):
    async def go():
        h = make()
        old = await fill(h.session)
        corrected = await h.session.apply(TurnEvidence("", slot_readings={"ward": "7"}), expected_revision=old.revision)
        if corrected.next_goal.kind != "confirm":
            corrected = await fill(h.session)
        assert corrected.revision > old.revision
        out = await h.runner.screen_action("confirm", old.revision)
        now = h.session.snapshot()
        assert now.confirmation.screen == 0 and not now.confirmation.sealed, "an old read-back's tap was counted"
        assert out.source == "template" and out.text == h.template(now), "the current read-back was not replayed"

    asyncio.run(go())


def test_a_bare_correction_after_an_abandoned_reading_leaves_the_seal(make):
    async def go():
        reader = FakeReader([{"location": "Peelamedu Coimbatore"}], delay_s=0.05)
        h = make(reader=reader, worder=FakeWorder([[(0.0, "A.")]]))
        reader.before_return = lambda i: h.runner.supersede() if i == 0 else None  # the reading is in flight
        await fill(h.session, until="llm")
        a = asyncio.create_task(h.runner.run_turn(CallerTurn("an answer")))
        await wait_for(lambda: len(reader.calls) == 1, what="the abandoned reading to start")
        await asyncio.sleep(0.1)
        sealed = await seal(h.session)
        assert sealed.confirmation.sealed
        assert sealed.fields["location"].value == FILL["location"], "the abandoned reading landed on the draft"
        out = await h.runner.run_turn(CallerTurn(h.session.locale_cfg["correction_verbs"][0]))
        await asyncio.sleep(0.4)
        a.cancel()
        now = h.session.snapshot()
        assert now.revision == sealed.revision and now.confirmation.sealed, "an earlier reading reopened the draft"
        assert out.goal == "closing" and out.source == "template" and out.text == h.template(now)

    asyncio.run(go())


def test_a_correction_with_a_value_read_this_turn_reopens_to_the_new_read_back(make):
    new_place = "Coimbatore Peelamedu 2nd street"

    async def go():
        reader = FakeReader([{"location": new_place}])
        h = make(reader=reader)
        sealed = await seal(h.session)
        neg = h.session.locale_cfg["reopen_negations"][0]
        out = await h.runner.run_turn(CallerTurn(f"{neg}, Peelamedu-la"))
        now = h.session.snapshot()
        assert [rev for _, rev, _ in reader.calls] == [sealed.revision], "the correction was not read this turn"
        assert now.fields["location"].value == new_place
        assert now.revision == sealed.revision + 1 and not now.confirmation.sealed
        assert out.revision == now.revision and out.goal == "confirm"
        assert out.source == "template" and out.text == h.template(now), "the new read-back was not spoken exactly"

    asyncio.run(go())
