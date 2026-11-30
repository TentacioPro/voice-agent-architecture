"""The shape and guarantees Layer 2 relies on when it consumes the session (D043, D044).

Bugs caught: two overlapping turns both write against the same revision; grace deadlines stored in a
process-local monotonic clock that a second worker cannot compare; intent words leaking into the
spoken location; a snapshot or stored draft that cannot say which turn, agent version, locale,
vocabulary, and research data produced it; near-miss seal spellings counted as a seal word; dead hooks
left on the orchestrator.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from voice_runtime.workflow.civic.core.safety_guard import SafetyVerdict
from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.session import (
    DomainPlugin,
    GrievanceSession,
    SessionProtocol,
    StaleRevision,
    TurnEvidence,
    default_locale,
)

from .conftest import say

pytestmark = pytest.mark.layer3


def test_overlapping_turns_cannot_both_write_one_revision(store):
    async def slow(text: str) -> SafetyVerdict:
        await asyncio.sleep(0.05)
        return SafetyVerdict(triggered=False)

    s = GrievanceSession("race", store=store, classifier=slow)
    s.grant_consent("screen")
    rev = s.snapshot().revision

    async def both():
        a = s.apply(TurnEvidence("Coimbatore Gandhipuram 3rd street-la streetlight eriyala"), expected_revision=rev)
        b = s.apply(TurnEvidence("Madurai Periyar bus stand kitta kuppai"), expected_revision=rev)
        return await asyncio.gather(a, b, return_exceptions=True)

    results = asyncio.run(both())
    assert sum(isinstance(r, StaleRevision) for r in results) == 1, results
    assert s.snapshot().revision == rev + 1


def test_grace_deadlines_are_wall_clock_time():
    store = SQLiteDraftStore(":memory:")
    assert abs(store.clock.now() - time.time()) < 5


@pytest.mark.parametrize(
    ("text", "starts", "excludes"),
    [
        ("streetlight eriyala, Coimbatore Gandhipuram 3rd street-la", "Coimbatore", "streetlight"),
        ("kuppai romba irukku Madurai Periyar bus stand kitta", "Madurai", "kuppai"),
        ("kuppai edukkala bus stand pakkathula", "bus", "kuppai"),
    ],
)
def test_spoken_location_starts_after_the_intent_words(new_session, text, starts, excludes):
    spoken = say(new_session("span"), text).fields["location_spoken"].value
    assert spoken.startswith(starts), spoken
    assert excludes not in spoken.lower()


def test_snapshot_and_draft_carry_turn_and_versions(new_session, store):
    s = new_session("versions")
    first = say(s, "Coimbatore Gandhipuram 3rd street-la streetlight eriyala")
    second = say(s, "rendu naala")
    assert first.turn_id and second.turn_id and first.turn_id != second.turn_id
    v = second.versions
    assert v["locale"] == default_locale()["version"] == "2.2.0"
    assert v["vocabulary"] and v["research"] and v["overlay"]
    assert "agent_version" in second.__dataclass_fields__
    payload = store.get("versions").payload
    assert payload["versions"] == v
    assert payload["turn_id"] == second.turn_id


def test_session_meets_the_generic_protocol_with_a_civic_plugin(new_session):
    s = new_session("proto")
    assert isinstance(s, SessionProtocol)
    assert isinstance(s.plugin, DomainPlugin)
    assert s.plugin.name == "civic_grievance_tn"


def test_seal_phrases_hold_no_near_miss_spellings():
    phrases = set(default_locale()["seal_phrases"])
    assert "உறுதி" in phrases
    assert not {"முறுதி", "முருதி", "உருதி"} & phrases


def test_dead_orchestrator_hooks_are_gone():
    from voice_runtime.workflow.civic.core.orchestrator import VoiceOrchestrator

    assert not hasattr(VoiceOrchestrator, "hot_reload_vocab")
    from voice_runtime.workflow.civic.engine import CivicEngine

    assert not hasattr(CivicEngine().orch, "_oov_diffs")
