"""LLM pieces are fragments: TTS gets whole sentences, not one request per fragment (heard as broken audio)."""

import asyncio

from voice_runtime.voice.turn.providers import CallerTurn

from .conftest import fill
from .fakes import FakeWorder, wait_for


def test_fragments_reach_tts_as_one_sentence(make):
    async def go():
        worder = FakeWorder([[(0.0, "Which "), (0.01, "street "), (0.01, "is it on?")]])
        h = make(worder=worder)
        await fill(h.session, until="llm")
        task = asyncio.create_task(h.runner.run_turn(CallerTurn("an answer")))
        await wait_for(lambda: any("street" in t for t, _ in h.synth.texts), what="the sentence at TTS")
        await task
        spoken = [t for t, _ in h.synth.texts if "street" in t or "Which" in t]
        assert spoken == ["Which street is it on?"], spoken

    asyncio.run(go())
