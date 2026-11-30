"""Per-stage timestamps from the fake providers, the lab half of the latency plan.

With known fake delays, the trace must place each stage where the delays put it, so that a hosted run's trace
can attribute a miss to end of turn, ASR, the LLM reading, the first LLM phrase, or TTS. The gates are read from
the pinned release. These are lab timings with fake providers, not evidence for the 500 ms or 900 ms gates.
"""

from __future__ import annotations

import asyncio

import pytest

from .conftest import fill
from .fakes import FakeReader, FakeSTT, FakeSynth, FakeWorder

pytestmark = pytest.mark.layer2

ASR, READ, PHRASE, TTS = 0.12, 0.08, 0.15, 0.06


def test_stage_timestamps_follow_the_fake_provider_timing(make, release):
    async def go():
        h = make(reader=FakeReader([{}], delay_s=READ), worder=FakeWorder([[(PHRASE, "Sollunga.")]]),
                 synth=FakeSynth(first_delay_s=TTS))
        await fill(h.session, until="llm")
        turn = await FakeSTT(ASR, clock=h.sink.clock).commit("an answer")
        await h.runner.run_turn(turn)
        at = {e.name: e for e in h.trace.events}
        for name in ("last_word", "asr_final", "reading", "llm_first_phrase", "tts_first_audio", "first_audio_out"):
            assert name in at, f"stage {name} not traced"
        assert at["last_word"].at == turn.last_word_at and at["asr_final"].at == turn.final_at
        span = at["first_audio_out"].at - at["last_word"].at
        expected = ASR + READ + PHRASE + TTS
        assert expected - 0.01 <= span <= expected + 0.12, f"last word to first audio {span * 1000:.0f} ms"
        first_phrase = at["llm_first_phrase"].at - at["reading"].at
        assert first_phrase >= PHRASE - 0.01
        gate = at["first_audio_out"].details
        assert gate.get("gate_ms") == release.deadlines.first_audio_gate_ms
        assert gate.get("elapsed_ms") == pytest.approx(span * 1000, abs=1.0)

    asyncio.run(go())


def test_a_template_turn_reports_its_first_audio_without_an_llm_stage(make, release):
    async def go():
        h = make(synth=FakeSynth(first_delay_s=TTS))
        await fill(h.session)
        turn = await FakeSTT(ASR, clock=h.sink.clock).commit("hmm")
        await h.runner.run_turn(turn)
        names = [e.name for e in h.trace.events]
        assert "first_audio_out" in names and "llm_first_phrase" not in names, names

    asyncio.run(go())
