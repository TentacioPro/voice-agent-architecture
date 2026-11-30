"""Each call pins one runtime release and one agent version, and each turn's trace carries the call ID, turn ID,
context revision, release, and agent version.

Bugs caught: a publish mid-call changes a live call; the definition is re-resolved per turn; a trace event
cannot be tied to its call, turn, or revision.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.definition import AgentDefinition
from voice_runtime.voice.turn.providers import CallerTurn

pytestmark = pytest.mark.layer2


def test_every_turn_event_carries_the_call_identity(make):
    async def go():
        h = make()
        yes = h.session.locale_cfg["consent_words"]["yes"][0]
        outs = [await h.runner.run_turn(CallerTurn(yes)),
                await h.runner.run_turn(CallerTurn("Gandhipuram-la streetlight eriyala"))]
        assert h.trace.events, "no trace events"
        for out in outs:
            mine = [e for e in h.trace.events if e.turn_id == out.turn_id]
            assert out.turn_id and mine, f"no events for turn {out.turn_id!r}"
        for e in h.trace.events:
            assert e.call_id == h.session.call_id and e.turn_id
            assert e.release == h.pin.release.id and e.agent_version == h.pin.definition.version
            assert isinstance(e.revision, int)
        last = [e for e in h.trace.events if e.turn_id == outs[-1].turn_id]
        assert last[-1].revision == outs[-1].revision == h.session.snapshot().revision

    asyncio.run(go())


def test_a_publish_mid_call_never_changes_the_live_call(make):
    published = {"v": AgentDefinition("civic-ta", "v1", level="guided")}
    resolves = []

    def resolve():
        resolves.append(published["v"].version)
        return published["v"]

    async def go():
        h = make(resolve=resolve)
        published["v"] = AgentDefinition("civic-ta", "v2", level="scripted")
        yes = h.session.locale_cfg["consent_words"]["yes"][0]
        await h.runner.run_turn(CallerTurn(yes))
        await h.runner.run_turn(CallerTurn("Gandhipuram-la streetlight eriyala"))
        assert resolves == ["v1"], f"the definition was resolved again: {resolves}"
        versions = {e.agent_version for e in h.trace.events}
        assert versions == {"v1"}, versions
        assert h.session.snapshot().agent_version == "v1"

    asyncio.run(go())
