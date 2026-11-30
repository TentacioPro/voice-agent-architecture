"""Speculative understanding (D051): the LLM reading starts on the caller's pause, before the turn commits, and is
reused only when the committed text and the revision still match. It never writes state or speaks.

Bugs caught: a turn the deterministic reader cannot settle still waits for the reading after commit; a reading
started on the pause lands after the caller resumed; a reading of different words, or of an older revision, is
reused; speculation writes the draft or plays audio before commit; it runs before consent, on a template goal,
or on a turn the deterministic reader already settles. Delays come from the fakes; deadlines from the release.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.turn.providers import CallerTurn
from voice_runtime.workflow.civic.session import TurnEvidence

from .conftest import fill
from .fakes import FakeReader, FakeSTT, FakeSynth, FakeWorder, wait_for

pytestmark = pytest.mark.layer2

UNSETTLED = "romba naala oru problem irukku"
SETTLED = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"
ISSUE = {"issue": "streetlight not burning"}


def _names(h) -> list[str]:
    return [e.name for e in h.trace.events]


def test_a_reading_starts_on_the_pause_and_is_reused_at_commit(make):
    async def go():
        h = make(reader=FakeReader([ISSUE], delay_s=0.05), worder=FakeWorder([[(0.0, "Sari.")]]))
        h.session.grant_consent("screen")
        h.runner.on_pause(UNSETTLED)
        await wait_for(lambda: len(h.reader.calls) == 1, what="the speculative reading to start before commit")
        await h.runner.run_turn(CallerTurn(UNSETTLED))
        assert len(h.reader.calls) == 1, "the committed turn read again instead of reusing the speculation"
        assert h.session.snapshot().fields["issue"].value == "streetlight_out"
        assert "speculation_used" in _names(h)

    asyncio.run(go())


def test_a_resume_cancels_the_speculation_and_nothing_of_it_lands(make):
    async def go():
        reader = FakeReader([{"location_landmark": "near the old temple"}, {}], delay_s=0.05)
        h = make(reader=reader, worder=FakeWorder([[(0.0, "Sari.")]]))
        reader.before_return = lambda i: h.runner.on_resume() if i == 0 else None  # the reading is in flight
        await fill(h.session, until="llm")
        before = h.session.snapshot()
        h.runner.on_pause("near the old temple")
        await wait_for(lambda: len(reader.calls) == 1, what="the speculative reading")
        await asyncio.sleep(0.1)
        await h.runner.run_turn(CallerTurn("near the old temple, no, sorry, hmm"))
        snap = h.session.snapshot()
        assert snap.fields["location_landmark"].value != "near the old temple", "a cancelled speculation landed"
        assert "speculation_cancelled" in _names(h)
        assert len(reader.calls) == 2 and snap.revision >= before.revision

    asyncio.run(go())


def test_a_changed_committed_text_discards_the_speculation(make):
    async def go():
        h = make(reader=FakeReader([{"location_landmark": "near the water tank"},
                                    {"location_landmark": "near the bus stand"}]),
                 worder=FakeWorder([[(0.0, "Sari.")]]))
        await fill(h.session, until="llm")
        h.runner.on_pause("water tank pakkathula")
        await wait_for(lambda: len(h.reader.calls) == 1, what="the speculative reading")
        await h.runner.run_turn(CallerTurn("illa, bus stand pakkathula"))
        assert len(h.reader.calls) == 2
        assert h.session.snapshot().fields["location_landmark"].value == "near the bus stand"
        assert "speculation_discarded" in _names(h)

    asyncio.run(go())


def test_a_moved_revision_discards_the_speculation(make):
    async def go():
        h = make(reader=FakeReader([{"location_landmark": "near the water tank"}, {}]),
                 worder=FakeWorder([[(0.0, "Sari.")]]))
        snap = await fill(h.session, until="llm")
        h.runner.on_pause("water tank pakkathula")
        await wait_for(lambda: len(h.reader.calls) == 1, what="the speculative reading")
        await h.session.apply(TurnEvidence("", slot_readings={"ward": "12"}), expected_revision=snap.revision)
        await h.runner.run_turn(CallerTurn("water tank pakkathula"))
        assert len(h.reader.calls) == 2, "a reading of an older revision was reused"
        assert h.session.snapshot().fields["location_landmark"].value != "near the water tank"
        assert "speculation_discarded" in _names(h)

    asyncio.run(go())


def test_speculation_never_writes_or_speaks_before_commit(make):
    async def go():
        h = make(reader=FakeReader([ISSUE]), worder=FakeWorder([[(0.0, "Sari.")]]))
        h.session.grant_consent("screen")
        before = h.session.snapshot()
        h.runner.on_pause(UNSETTLED)
        await wait_for(lambda: len(h.reader.calls) == 1, what="the speculative reading")
        await asyncio.sleep(0.05)
        after = h.session.snapshot()
        assert after.revision == before.revision and after.fields["issue"].status == "missing"
        assert h.sink.played == [] and h.worder.contracts == []
        await h.runner.run_turn(CallerTurn(UNSETTLED))
        assert h.session.snapshot().fields["issue"].value == "streetlight_out"

    asyncio.run(go())


def test_no_speculation_before_consent_on_a_template_goal_or_on_a_settled_turn(make):
    async def go():
        h = make(reader=FakeReader([ISSUE] * 3))
        h.runner.on_pause(UNSETTLED)
        await asyncio.sleep(0.05)
        assert h.reader.calls == [], "speculation ran before consent"
        h.session.grant_consent("screen")
        h.runner.on_pause(SETTLED)
        await asyncio.sleep(0.05)
        assert h.reader.calls == [], "speculation ran on a turn the deterministic reader settles"
        await fill(h.session)
        h.runner.on_pause(UNSETTLED)
        await asyncio.sleep(0.05)
        assert h.reader.calls == [], "speculation ran on a template goal"
        assert "speculation_started" not in _names(h)
        h2 = make(call_id="call-l2-b", reader=FakeReader([ISSUE]))
        h2.session.grant_consent("screen")
        h2.runner.on_pause(UNSETTLED)
        await wait_for(lambda: len(h2.reader.calls) == 1, what="speculation on an unsettled, consented llm goal")

    asyncio.run(go())


def test_speculation_hides_the_reading_inside_the_endpointing_wait(make, release):
    read, phrase, tts, endpoint = 0.25, 0.15, 0.06, 0.5

    async def go():
        h = make(reader=FakeReader([ISSUE], delay_s=read), worder=FakeWorder([[(phrase, "Sari.")]]),
                 synth=FakeSynth(first_delay_s=tts))
        h.session.grant_consent("screen")
        stt = FakeSTT(endpoint, clock=h.sink.clock)
        commit = asyncio.create_task(stt.commit(UNSETTLED))
        await asyncio.sleep(0.01)
        h.runner.on_pause(UNSETTLED)  # VAD's pause, before the endpointing delay ends
        turn = await commit
        await h.runner.run_turn(turn)
        at = {e.name: e for e in h.trace.events}
        assert "first_audio_out" in at, "no audio"
        span = at["first_audio_out"].at - turn.last_word_at
        assert span <= endpoint + phrase + tts + 0.08, f"last word to first audio {span * 1000:.0f} ms"
        assert len(h.reader.calls) == 1

    asyncio.run(go())
