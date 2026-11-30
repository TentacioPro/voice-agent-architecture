"""A speculative reading the committed turn does not reuse is cancelled at commit (D051).

Bugs caught: a reading started on the pause keeps its LLM call running after the committed turn took another path,
so an emergency turn holds an LLM request open during guidance, and a settled turn pays for a reading it never uses.
The hazard phrase comes from the locale data.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.turn.emergency import EmergencyAudio
from voice_runtime.voice.turn.providers import CallerTurn

from .conftest import write_clips
from .fakes import FakeReader, FakeWorder, wait_for
from .test_emergency_offline import _hazard

pytestmark = pytest.mark.layer2

UNSETTLED = "romba naala oru problem irukku"
SETTLED = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


def test_an_emergency_turn_cancels_the_speculative_reading(make, tmp_path):
    text, gid = _hazard()
    write_clips(tmp_path, [gid])

    async def go():
        h = make(reader=FakeReader([{}], delay_s=5.0), worder=FakeWorder([[(0.0, "Sari.")]]),
                 emergency_audio=EmergencyAudio.load(tmp_path))
        h.session.grant_consent("screen")
        h.runner.on_pause(UNSETTLED)
        await wait_for(lambda: len(h.reader.calls) == 1, what="the speculative reading")
        out = await h.runner.run_turn(CallerTurn(text))
        assert out.source == "emergency_audio"
        await asyncio.sleep(0)
        assert h.reader.cancelled == 1, "the LLM reading kept running through emergency guidance"

    asyncio.run(go())


def test_a_settled_turn_cancels_the_speculative_reading(make):
    async def go():
        h = make(reader=FakeReader([{}], delay_s=5.0), worder=FakeWorder([[(0.0, "Sari.")]]))
        h.session.grant_consent("screen")
        h.runner.on_pause(UNSETTLED)
        await wait_for(lambda: len(h.reader.calls) == 1, what="the speculative reading")
        await h.runner.run_turn(CallerTurn(SETTLED))
        await asyncio.sleep(0)
        assert len(h.reader.calls) == 1
        assert h.reader.cancelled == 1, "an unused speculative reading kept running after commit"

    asyncio.run(go())
