"""Conversation quality with fake providers (D050): several fields from one utterance, no re-asking, replies in
the caller's language, varied wording, a templated acknowledgement when the reply is slow, and quality metrics
in the trace.

Bugs caught: a caller who gives the problem and the place at once is asked for the place again; a filled field is
asked a second time; an English caller is answered in Tamil wording; the same sentence is said twice in a row;
dead air past the 500 ms gate while the LLM or TTS is slow, or an acknowledgement that states a fact or plays
over a barge-in; the trace cannot say how often a call fell back or was blocked.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.turn.acknowledgements import Acknowledgements
from voice_runtime.voice.turn.guards import GroundingGuard
from voice_runtime.voice.turn.providers import CallerTurn

from .conftest import FILL, fill, seal_word
from .fakes import FakeReader, FakeSTT, FakeSynth, FakeWorder, wait_for

pytestmark = pytest.mark.layer2

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


def test_one_utterance_fills_every_field_it_names(make):
    async def go():
        h = make(worder=FakeWorder([[(0.0, "Sari.")]]))
        h.session.grant_consent("screen")
        out = await h.runner.run_turn(CallerTurn(OPENING))
        snap = h.session.snapshot()
        for name in ("issue", "location", "district", "local_body"):
            assert snap.fields[name].status in ("valid", "tentative"), (name, snap.fields[name])
        assert out.revision == snap.revision == 1, "the fields did not land in one turn"

    asyncio.run(go())


def test_one_llm_reading_fills_every_field_it_names(make):
    async def go():
        h = make(reader=FakeReader([{"issue": "streetlight not burning", "location": FILL["location"]}]),
                 worder=FakeWorder([[(0.0, "Sari.")]]))
        h.session.grant_consent("screen")
        await h.runner.run_turn(CallerTurn("enga veetu pakkam romba naala problem"))
        snap = h.session.snapshot()
        assert snap.fields["issue"].value == "streetlight_out" and snap.fields["location"].status == "valid"

    asyncio.run(go())


def test_a_filled_field_is_never_asked_again(make):
    def answer(h):
        def read(text):
            g = h.session.snapshot().next_goal
            return {g.field: FILL.get(g.field, f"test {g.field}")} if g.field else {}

        return read

    async def go():
        reader = FakeReader()
        h = make(reader=reader, worder=FakeWorder([[(0.0, f"Q{i}.")] for i in range(12)]))
        reader.script = [answer(h)] * 12
        h.session.grant_consent("screen")
        asked: list[str] = []
        out = None
        for _ in range(10):
            filled = {k for k, f in h.session.snapshot().fields.items() if f.status != "missing"}
            out = await h.runner.run_turn(CallerTurn("idhu dhaan"))
            if out.goal == "confirm":
                break
            assert out.goal == "ask_field" and out.field, out
            assert out.field not in filled, f"{out.field} was asked again after it was filled"
            asked.append(out.field)
        assert out is not None and out.goal == "confirm", f"never reached the read-back: {asked}"
        assert len(asked) == len(set(asked)), asked

    asyncio.run(go())


@pytest.mark.parametrize("text,mix", [
    ("தெருவிளக்கு ரெண்டு நாளா எரியல", "ta"),
    ("the street light near my house has not worked for two days", "en"),
    ("streetlight rendu naala eriyala pa", "tanglish"),
])
def test_the_llm_reply_mirrors_the_callers_language(make, text, mix):
    async def go():
        h = make(worder=FakeWorder([[(0.0, "Sari.")]]))
        await fill(h.session, until="llm")
        out = await h.runner.run_turn(CallerTurn(text))
        assert h.worder.contracts and h.worder.contracts[-1].language == mix
        assert out.language == mix

    asyncio.run(go())


def test_wording_for_a_repeated_goal_never_repeats_a_sentence(make):
    async def go():
        same = "Entha street-nu sollunga."
        h = make(worder=FakeWorder([[(0.0, same)]] * 4))
        await fill(h.session, until="llm")
        spoken = []
        for _ in range(4):
            out = await h.runner.run_turn(CallerTurn("hmm"))
            spoken.append(out.text)
        assert all(spoken) and len(set(spoken)) == len(spoken), spoken
        assert same in h.worder.contracts[1].avoid, "the contract did not name the earlier wording"

    asyncio.run(go())


def _acks(h) -> tuple[str, ...]:
    return Acknowledgements.from_data().texts.get(h.session.language, ())


def test_a_slow_reply_gets_a_templated_acknowledgement_within_the_first_audio_gate(make, release):
    gate = release.deadlines.first_audio_gate_ms / 1000

    async def go():
        h = make(worder=FakeWorder([[(1.0, "Late.")]]), synth=FakeSynth(first_delay_s=0.3))
        await h.runner.start()
        snap = await fill(h.session, until="llm")
        turn = await FakeSTT(0.12, clock=h.sink.clock).commit("an answer")
        mark = len(h.sink.played)
        await h.runner.run_turn(turn)
        assert len(h.sink.played) > mark, "nothing played on a slow turn"
        first = h.sink.played[mark]
        assert first[0].source == "ack", [c.source for c, _ in h.sink.played[mark:]]
        assert first[1] - turn.last_word_at <= gate, f"acknowledgement at {(first[1] - turn.last_word_at) * 1000:.0f} ms"
        assert first[0].text in _acks(h)
        assert not any(ch.isdigit() for ch in first[0].text)
        assert GroundingGuard.from_research().check(first[0].text, (), h.session.language).ok
        assert not any(lab and lab in first[0].text for f in snap.speakable_facts for lab in f.labels.values())
        assert any(c.source in ("fallback", "tts") for c, _ in h.sink.played[mark + 1:]), "no substantive reply"

    asyncio.run(go())


def test_an_acknowledgement_stops_on_barge_in(make):
    async def go():
        h = make(worder=FakeWorder([[(1.0, "Late.")]]), synth=FakeSynth(first_delay_s=0.3))
        await h.runner.start()
        await fill(h.session, until="llm")
        t = asyncio.create_task(h.runner.run_turn(CallerTurn("an answer")))
        await wait_for(lambda: any(c.source == "ack" for c, _ in h.sink.played), what="the acknowledgement")
        cut = h.sink.clock()
        h.runner.supersede()
        await asyncio.sleep(1.2)
        t.cancel()
        assert h.sink.clears and h.sink.clears[-1] >= cut
        assert h.sink.texts(after=cut + 0.001) == [], "the turn kept speaking after the barge-in"

    asyncio.run(go())


def test_a_fast_reply_plays_no_acknowledgement(make):
    async def go():
        h = make(worder=FakeWorder([[(0.02, "Sollunga.")]]))
        await h.runner.start()
        await fill(h.session, until="llm")
        mark = len(h.sink.played)
        await h.runner.run_turn(CallerTurn("an answer"))
        sources = [c.source for c, _ in h.sink.played[mark:]]
        assert sources and "ack" not in sources and sources[0] == "tts", sources

    asyncio.run(go())


def test_the_trace_records_quality_per_turn_and_per_call(make, release):
    deadline = release.deadlines.llm_first_phrase_ms / 1000

    async def go():
        h = make(worder=FakeWorder([[(0.0, "Sollunga.")], [(deadline + 0.2, "Late.")],
                                    [(0.0, "Is it near Chennai?")], [(0.0, "Innum sollunga.")]]))
        await fill(h.session, until="llm")
        outs = [await h.runner.run_turn(CallerTurn(t)) for t in ("one", "two", "three")]
        snap = await fill(h.session)
        seal_out = await h.runner.run_turn(CallerTurn(seal_word(h.session)))
        await h.runner.screen_action("confirm", snap.revision)
        await h.runner.aclose()
        per_turn = {e.turn_id: e.details for e in h.trace.events if e.name == "turn_summary"}
        assert all(o.turn_id in per_turn for o in outs), "turns without a summary"
        assert [per_turn[o.turn_id]["fallback"] for o in outs] == [False, True, True]
        assert [per_turn[o.turn_id]["guard_block"] for o in outs] == [False, False, True]
        assert [per_turn[o.turn_id]["reply"] for o in outs] == ["llm", "template", "template"]
        assert per_turn[seal_out.turn_id]["reply"] == "template"
        assert h.session.snapshot().confirmation.sealed
        sealed = [d for d in per_turn.values() if d.get("turns_to_completion")]
        assert sealed and sealed[-1]["turns_to_completion"] == len(per_turn)
        calls = [e.details for e in h.trace.events if e.name == "call_summary"]
        assert len(calls) == 1
        assert calls[0]["routine_turns"] == 3
        assert calls[0]["fallback_rate"] == pytest.approx(2 / 3) and calls[0]["block_rate"] == pytest.approx(1 / 3)

    asyncio.run(go())
