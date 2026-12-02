"""The turn runner calls Layer 3 directly (D050): one emergency check per turn, one turn ID in both layers, and the
language markers read from the locale.

Bugs caught: a turn runs the emergency rules twice (once in Layer 2, again in `apply()`); the draft records a
turn ID the trace does not have; Layer 2 keeps its own copy of the Tanglish markers or a stand-in for the Layer 3
calls. The markers' version comes from the locale data.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

import voice_runtime.voice.turn as turn_pkg
from voice_runtime.voice.turn.language import detect_language, markers_version
from voice_runtime.voice.turn.providers import CallerTurn
from voice_runtime.workflow.civic.session import default_locale

from .fakes import FakeReader, FakeWorder

pytestmark = pytest.mark.layer2


def test_one_emergency_check_and_one_turn_id_per_turn(make):
    async def go():
        h = make(reader=FakeReader([{"issue": "streetlight not burning"}]), worder=FakeWorder([[(0.0, "Sari.")]]))
        h.session.grant_consent("screen")
        texts: list[str] = []
        evaluate = h.session.safety.evaluate

        async def counted(text: str):
            texts.append(text)
            return await evaluate(text)

        h.session.safety.evaluate = counted
        out = await h.runner.run_turn(CallerTurn("romba naala oru problem irukku"))
        assert len(texts) == 1, f"the emergency rules ran {len(texts)} times for one turn"
        snap = h.session.snapshot()
        assert snap.turn_id == out.turn_id
        assert h.session.store.get(h.session.call_id).payload["turn_id"] == out.turn_id

    asyncio.run(go())


def test_language_markers_come_from_the_locale():
    root = Path(turn_pkg.__file__).parent
    assert not (root / "data" / "language_markers.yaml").exists(), "Layer 2 keeps its own markers"
    assert not (root / "layer3_pending.py").exists(), "the Layer 3 stand-ins are still in use"
    locale = default_locale()
    assert markers_version(locale) == locale["language_markers"]["version"]
    custom = {"language_markers": {"version": "t", "words": ["zorbo"], "suffixes": []}}
    assert detect_language("zorbo please help", custom, "en") == "tanglish"
    assert detect_language("zorbo please help", {"language_markers": {"words": [], "suffixes": []}}, "en") == "en"
