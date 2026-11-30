"""Guard data versions in the trace, the deterministic reader before the LLM reading, and the pending state-API
stand-in (D050).

Bugs caught: the filing guard's phrase list changes without the trace saying which list held a clause; the LLM
reading runs on a turn the deterministic reader already settled, adding its latency for nothing; it is skipped on
a turn that still needs it. Versions are read from the data.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import yaml

import voice_runtime.voice as voice_pkg
from voice_runtime.voice.turn.guards import DATA, FilingGuard
from voice_runtime.voice.turn.providers import CallerTurn

from .conftest import fill
from .fakes import FakeReader, FakeWorder

pytestmark = pytest.mark.layer2

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


def _filing_version() -> str:
    return str(yaml.safe_load((DATA / "filing_claims.yaml").read_text(encoding="utf-8"))["version"])


def test_the_filing_guard_carries_its_data_version():
    v = _filing_version()
    assert v and FilingGuard.from_data().version == v


def test_every_guard_event_names_the_filing_claims_version(make):
    async def go():
        h = make(worder=FakeWorder([[(0.0, "Sollunga.")]]))
        await fill(h.session, until="llm")
        await h.runner.run_turn(CallerTurn("an answer"))
        guards = [e for e in h.trace.events if e.name == "guard"]
        assert guards and all(e.details.get("filing_claims") == _filing_version() for e in guards)

    asyncio.run(go())


def test_the_llm_reading_is_skipped_when_the_deterministic_reader_fills_the_goal(make):
    async def go():
        h = make(reader=FakeReader([{"issue": "garbage not collected"}]), worder=FakeWorder([[(0.0, "Sari.")]]))
        h.session.grant_consent("screen")
        out = await h.runner.run_turn(CallerTurn(OPENING))
        snap = h.session.snapshot()
        assert h.reader.calls == [], "the LLM reading ran on a turn the deterministic reader settled"
        assert snap.fields["issue"].value == "streetlight_out" and out.revision == snap.revision

    asyncio.run(go())


def test_the_llm_reading_runs_when_the_goal_is_still_unfilled(make):
    async def go():
        h = make(reader=FakeReader([{"issue": "streetlight not burning"}]), worder=FakeWorder([[(0.0, "Sari.")]]))
        h.session.grant_consent("screen")
        before = h.session.snapshot()
        await h.runner.run_turn(CallerTurn("romba naala oru problem irukku"))
        snap = h.session.snapshot()
        assert len(h.reader.calls) == 1, "the LLM reading did not run on an unfilled goal"
        assert snap.fields["issue"].value == "streetlight_out"
        assert h.reader.calls[0][1] >= before.revision

    asyncio.run(go())


@pytest.mark.xfail(strict=True, reason="until Layer 3 adds is_confirmation(text) (D050); voice/ reads seal_phrases")
def test_layer2_never_reads_seal_phrases():
    root = Path(voice_pkg.__file__).parent
    hits = [str(p.relative_to(root)) for p in root.rglob("*.py") if "seal_phrases" in p.read_text(encoding="utf-8")]
    assert hits == [], hits
