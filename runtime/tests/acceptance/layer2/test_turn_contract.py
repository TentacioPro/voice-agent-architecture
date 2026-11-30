"""The turn contract: steps in order, the LLM words only `llm` goals at the guided or open level, and a missed
LLM deadline plays the scripted fallback (D037, D043).

Bugs caught: the LLM is called on a scripted agent; a missing level does not default to guided; a slow LLM leaves
dead air or its late text plays after the fallback; understanding runs after wording, or the guard after TTS.
The deadline is read from the pinned release.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.definition import AgentDefinition
from voice_runtime.voice.turn.providers import CallerTurn
from voice_runtime.workflow.civic.session import TurnEvidence

from .conftest import fill
from .fakes import FakeReader, FakeWorder

pytestmark = pytest.mark.layer2

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


def test_a_missed_llm_deadline_plays_the_scripted_fallback_and_drops_late_text(make, release):
    deadline = release.deadlines.llm_first_phrase_ms / 1000

    async def go():
        h = make(worder=FakeWorder([[(deadline + 0.25, "LLM-late.")]]))
        snap = await fill(h.session, until="llm")
        start = h.sink.clock()
        out = await h.runner.run_turn(CallerTurn("an answer"))
        await asyncio.sleep(0.4)
        assert out.fallback_used and out.source == "template"
        first = h.sink.first(lambda c: True)
        assert first is not None and first[0].source == "fallback"
        assert first[0].text == h.session.fallback_prompt(snap.next_goal)
        assert first[1] - start <= deadline + 0.15, f"fallback took {(first[1] - start) * 1000:.0f} ms"
        assert not any("LLM-late" in t for t in h.sink.texts()), "late LLM text played after the fallback"

    asyncio.run(go())


def test_a_fast_llm_reply_is_spoken_under_the_contract(make):
    async def go():
        h = make(worder=FakeWorder([[(0.02, "Entha street-nu sollunga.")]]))
        h.session.grant_consent("screen")
        await h.session.apply(TurnEvidence(OPENING), expected_revision=0)
        out = await h.runner.run_turn(CallerTurn("hmm"))
        snap = h.session.snapshot()
        assert not out.fallback_used and out.source == "llm"
        c = h.worder.contracts[0]
        assert (c.goal, c.revision, c.source, c.level) == (snap.next_goal, snap.revision, "llm", "guided")
        assert c.turn_id == out.turn_id == snap.turn_id and c.language == snap.language
        assert c.fallback_text == h.session.fallback_prompt(snap.next_goal)
        grounded = {f.key for f in snap.speakable_facts if f.grounding}
        assert grounded and {f.key for f in c.facts} == grounded, "the contract's facts are not the grounding facts"
        assert any("Entha street" in t for t in h.sink.texts())

    asyncio.run(go())


def test_a_definition_without_a_level_is_guided_and_lets_the_llm_word_routine_replies(make):
    definition = AgentDefinition.from_config("civic-ta", "v7", {"architecture": "civic_flow", "language": "ta-IN"})
    assert definition.level == "guided"

    async def go():
        h = make(resolve=lambda: definition, worder=FakeWorder([[(0.0, "Sollunga.")]]))
        await fill(h.session, until="llm")
        out = await h.runner.run_turn(CallerTurn("an answer"))
        assert len(h.worder.contracts) == 1 and out.source == "llm"

    asyncio.run(go())


def test_the_scripted_level_never_calls_the_llm_for_wording(make):
    async def go():
        h = make(level="scripted", worder=FakeWorder([[(0.0, "LLM words.")]]))
        snap = await fill(h.session, until="llm")
        out = await h.runner.run_turn(CallerTurn("an answer"))
        assert h.worder.contracts == [], "a scripted agent called the LLM"
        assert out.source == "template" and out.text == h.session.fallback_prompt(h.session.snapshot().next_goal)
        assert snap.next_goal.speech == "llm"  # the goal itself allowed the LLM; the level forbade it

    asyncio.run(go())


def test_the_turn_runs_its_steps_in_order(make):
    async def go():
        h = make(reader=FakeReader([{}]), worder=FakeWorder([[(0.0, "Sollunga.")]]))
        await fill(h.session, until="llm")
        await h.runner.run_turn(CallerTurn("an answer"))
        names = [e.name for e in h.trace.events]
        order = ["safety", "reading", "applied", "contract", "llm_first_phrase", "guard", "tts_first_audio",
                 "first_audio_out"]
        missing = [n for n in order if n not in names]
        assert not missing, f"stages not traced: {missing}"
        idx = [names.index(n) for n in order]
        assert idx == sorted(idx), f"stages out of order: {names}"

    asyncio.run(go())
