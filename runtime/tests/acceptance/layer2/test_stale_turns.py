"""Audio, LLM text, TTS chunks, and readings from a cancelled or superseded turn stay silent.

Bugs caught: today's path has no playback generation, so a barged-in reply keeps streaming; LLM text that
arrives after a barge-in is still sent to TTS; a slow LLM reading from an abandoned turn lands on the draft;
an old playout completion releases the next reply's slot.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.turn.providers import AudioChunk, CallerTurn

from .conftest import fill
from .fakes import FakeReader, FakeSynth, FakeWorder, wait_for

pytestmark = pytest.mark.layer2


def test_a_superseded_reply_stays_silent_and_the_next_reply_plays(make):
    async def go():
        h = make(worder=FakeWorder([[(0.0, "A-first."), (0.35, "A-late.")], [(0.0, "B-reply.")]]),
                 synth=FakeSynth(chunks=2, chunk_delay_s=0.2))
        await fill(h.session, until="llm")
        a = asyncio.create_task(h.runner.run_turn(CallerTurn("first answer")))
        await wait_for(lambda: any("A-first" in t for t in h.sink.texts()), what="turn A to start speaking")
        old = h.sink.played[0][0]
        cut = h.sink.clock()
        h.runner.supersede()
        leaked = h.gate.write(AudioChunk(old.turn_id, old.generation, old.revision, "A-leak", b"late", "tts"))
        b = await h.runner.run_turn(CallerTurn("second answer"))
        await asyncio.sleep(0.6)  # long enough for every late A piece and chunk
        a.cancel()
        assert leaked is False, "the gate accepted a chunk from the superseded generation"
        late = [t for t in h.sink.texts(after=cut) if t.startswith("A-")]
        assert late == [], f"superseded audio reached the caller: {late}"
        assert h.sink.clears and h.sink.clears[0] >= cut, "the sink was not cleared on supersede"
        assert any("B-reply" in t for t in h.sink.texts(after=cut)), "the next reply never played"
        assert all(c.generation == b.generation for c, t in h.sink.played if t >= cut and "B-" in c.text)

    asyncio.run(go())


def test_llm_text_after_a_supersede_is_never_synthesized(make):
    async def go():
        worder = FakeWorder([[(0.0, "A-first."), (0.05, "A-after-cut.")]])
        h = make(worder=worder)
        # The barge-in lands as the provider hands over its next piece: that text is already in flight.
        worder.before_yield = lambda text: h.runner.supersede() if text == "A-after-cut." else None
        await fill(h.session, until="llm")
        a = asyncio.create_task(h.runner.run_turn(CallerTurn("an answer")))
        await wait_for(lambda: any("A-first" in t for t, _ in h.synth.texts), what="the first clause at TTS")
        await asyncio.sleep(0.3)
        a.cancel()
        assert any("A-after-cut" in t for _, t, _ in worder.yielded), "the fake never handed over the late piece"
        assert not any("A-after-cut" in t for t, _ in h.synth.texts), "late LLM text was sent to TTS"
        assert not any("A-after-cut" in t for t in h.sink.texts()), "late LLM text reached the caller"

    asyncio.run(go())


def test_a_reading_from_a_superseded_turn_is_never_applied(make):
    async def go():
        reader = FakeReader([{"location_landmark": "near the old temple"}, {}], delay_s=0.05)
        h = make(reader=reader, worder=FakeWorder([[(0.0, "B-reply.")]] * 2))
        # The barge-in lands as the reading comes back: the result is already in flight, not cancellable.
        reader.before_return = lambda i: h.runner.supersede() if i == 0 else None
        before = await fill(h.session, until="llm")
        a = asyncio.create_task(h.runner.run_turn(CallerTurn("an answer")))
        await wait_for(lambda: len(reader.calls) == 1, what="the reading for turn A to start")
        await asyncio.sleep(0.1)
        await h.runner.run_turn(CallerTurn("sorry, say again"))
        await asyncio.sleep(0.2)
        a.cancel()
        snap = h.session.snapshot()
        assert snap.fields["location_landmark"].value != "near the old temple", "a superseded reading was applied"
        assert snap.revision == before.revision
        assert any("B-reply" in t for t in h.sink.texts()), "the next turn's reply never played"

    asyncio.run(go())


def test_a_stale_completion_never_releases_the_current_generation(make):
    h = make()
    old = h.gate.open("t#1", 1)
    h.gate.cancel(old.id)
    new = h.gate.open("t#2", 1)
    h.gate.complete(old.id)
    assert h.gate.current == new, "an old completion released the current generation"
    assert h.gate.write(AudioChunk("t#1", old.id, 1, "old-late")) is False
    assert h.gate.write(AudioChunk("t#2", new.id, 1, "new")) is True
    assert h.sink.texts() == ["new"]


def test_tts_chunks_after_hang_up_stay_silent(make):
    async def go():
        h = make(worder=FakeWorder([[(0.0, "A-long reply.")]]), synth=FakeSynth(chunks=4, chunk_delay_s=0.15))
        await fill(h.session, until="llm")
        a = asyncio.create_task(h.runner.run_turn(CallerTurn("an answer")))
        await wait_for(lambda: len(h.sink.played) >= 1, what="the first audio chunk")
        await h.runner.aclose()
        cut = h.sink.clock()
        await asyncio.sleep(0.6)
        a.cancel()
        assert h.sink.texts(after=cut) == [], "audio played after hang-up"
        assert h.synth.cancelled == 1, "TTS was not cancelled on hang-up"

    asyncio.run(go())
