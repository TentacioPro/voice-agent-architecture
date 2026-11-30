"""Emergency guidance needs no network, ASR, LLM, or live TTS (D026).

Bugs caught: today's path speaks emergency guidance through live TTS; a reply already streaming keeps playing
over the guidance; a missing guidance clip goes silent instead of failing at prewarm. The rule's text comes
from the locale data, so a vocabulary update cannot break the check.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.turn.emergency import EmergencyAudio
from voice_runtime.voice.turn.providers import CallerTurn
from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.session import GrievanceSession

from .conftest import fill, write_clips
from .fakes import Exploding, FakeWorder, wait_for

pytestmark = pytest.mark.layer2


def _hazard() -> tuple[str, str]:
    """A hazard phrase from the locale data and the guidance ID Layer 3 gives it."""
    probe = GrievanceSession("probe", store=SQLiteDraftStore(":memory:"))
    text = probe.locale_cfg["emergency_rules"][0]["keywords"][0]
    asyncio.run(probe.evaluate_emergency(text))
    verdict = probe.snapshot().emergency
    assert verdict.triggered, text
    return text, verdict.guidance_id


@pytest.mark.parametrize("consented", [False, True])
def test_guidance_plays_from_local_audio_with_no_providers(make, tmp_path, no_network, consented):
    text, gid = _hazard()
    clips = write_clips(tmp_path, [gid])

    async def go():
        h = make(reader=Exploding("reader"), worder=Exploding("worder"), synth=Exploding("synth"),
                 emergency_audio=EmergencyAudio.load(tmp_path))
        if consented:
            h.session.grant_consent("screen")
        out = await h.runner.run_turn(CallerTurn(text))
        assert out.source == "emergency_audio"
        played = [c for c, _ in h.sink.played]
        assert played and all(c.source == "emergency_audio" for c in played), [c.source for c in played]
        assert b"".join(c.pcm for c in played) == clips[(gid, h.session.language)]
        assert h.session.snapshot().next_goal.kind == "emergency_hold"

    asyncio.run(go())


def test_guidance_preempts_a_reply_in_progress(make, tmp_path):
    text, gid = _hazard()
    write_clips(tmp_path, [gid])

    async def go():
        h = make(worder=FakeWorder([[(0.0, "A-first."), (0.3, "A-late.")]]), emergency_audio=EmergencyAudio.load(tmp_path))
        await fill(h.session, until="llm")
        a = asyncio.create_task(h.runner.run_turn(CallerTurn("an answer")))
        await wait_for(lambda: any("A-first" in t for t in h.sink.texts()), what="the reply to start")
        cut = h.sink.clock()
        out = await h.runner.run_turn(CallerTurn(text))
        await asyncio.sleep(0.45)
        a.cancel()
        after = [c for c, t in h.sink.played if t >= cut]
        assert after and after[0].source == "emergency_audio", "guidance did not take the floor first"
        assert not any(c.text.startswith("A-") for c in after), "the old reply played over the guidance"
        assert h.gate.current is not None and h.gate.current.priority == "emergency"
        assert out.generation == h.gate.current.id

    asyncio.run(go())


def test_the_guidance_bank_loads_from_disk_and_a_missing_clip_fails_loudly(tmp_path, no_network):
    _, gid = _hazard()
    clips = write_clips(tmp_path, [gid])
    bank = EmergencyAudio.load(tmp_path)
    assert bank.clip(gid, "ta") == clips[(gid, "ta")]
    assert bank.clip(gid, "en") == clips[(gid, "en")]
    with pytest.raises(KeyError):
        bank.clip("guidance/NOT_A_RULE", "ta")
