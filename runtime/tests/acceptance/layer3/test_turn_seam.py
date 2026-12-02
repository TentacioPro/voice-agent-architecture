"""The Layer 3 calls the Layer 2 turn runner uses (D050): this turn's emergency verdict, the seal words, one turn ID
across both layers, and the language markers in the locale data.

Bugs caught: `apply()` runs the emergency rules (and the hazard classifier) a second time on words Layer 2 already
checked; a verdict for other words, or a forged one, stops `apply()` from checking a hazard; Layer 2 reads the
locale's seal words itself; a turn carries one ID in Layer 2's trace and another in the draft; the Tanglish markers
live in Layer 2 code instead of the locale. Phrases and versions come from the locale data.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.workflow.civic.core.safety_guard import SafetyVerdict
from voice_runtime.workflow.civic.session import TurnEvidence, default_locale

pytestmark = pytest.mark.layer3

PLAIN = "Coimbatore Gandhipuram 3rd street-la streetlight eriyala"


def _hazard() -> str:
    return default_locale()["emergency_rules"][0]["keywords"][0]


class CountingClassifier:
    def __init__(self) -> None:
        self.texts: list[str] = []

    async def __call__(self, text: str) -> SafetyVerdict:
        self.texts.append(text)
        return SafetyVerdict(False)


def test_apply_takes_this_turns_verdict_without_checking_again(new_session):
    clf = CountingClassifier()
    s = new_session("verdict-reuse", classifier=clf)

    async def go():
        verdict = await s.evaluate_emergency(PLAIN)
        await s.apply(TurnEvidence(PLAIN), expected_revision=s.revision, emergency=verdict)

    asyncio.run(go())
    assert clf.texts == [PLAIN], f"the emergency rules ran {len(clf.texts)} times for one turn"


def test_apply_checks_again_when_the_verdict_is_missing_or_for_other_words(new_session):
    clf = CountingClassifier()
    s = new_session("verdict-recheck", classifier=clf)

    async def go():
        await s.apply(TurnEvidence(PLAIN), expected_revision=s.revision)
        assert clf.texts == [PLAIN], "apply() without a verdict did not check the turn"
        other = await s.evaluate_emergency("rendu naala")
        await s.apply(TurnEvidence(PLAIN), expected_revision=s.revision, emergency=other)
        assert clf.texts == [PLAIN, "rendu naala", PLAIN], "a verdict for other words was trusted"

    asyncio.run(go())


def test_a_forged_quiet_verdict_never_hides_a_hazard(new_session):
    s = new_session("verdict-forged")
    snap = asyncio.run(s.apply(TurnEvidence(_hazard()), expected_revision=s.revision, emergency=SafetyVerdict(False)))
    assert snap.emergency.triggered and snap.next_goal.kind == "emergency_hold"


def test_is_confirmation_reads_the_locales_seal_words(new_session):
    s = new_session("seal-words")
    phrases = default_locale()["seal_phrases"]
    assert phrases
    for p in phrases:
        assert s.is_confirmation(p), p
        assert s.is_confirmation(f"sari {p}"), p
        assert not s.is_confirmation(f"streetlight rendu naala eriyala {p} illa"), "a sentence is not a seal"
    assert not s.is_confirmation("rendu naala")
    assert not s.is_confirmation("")


def test_turns_and_consent_answers_carry_layer_twos_turn_id(new_session, store):
    s = new_session("one-id")
    snap = asyncio.run(s.apply(TurnEvidence(PLAIN, turn_id="one-id#7"), expected_revision=s.revision))
    assert snap.turn_id == "one-id#7"
    assert store.get("one-id").payload["turn_id"] == "one-id#7"

    pending = new_session("one-id-consent", consent=False)
    assert pending.answer_consent("hmm", turn_id="one-id-consent#1").turn_id == "one-id-consent#1"
    yes = default_locale()["consent_words"]["yes"][0]
    granted = pending.answer_consent(yes, turn_id="one-id-consent#2")
    assert granted.consent == "granted" and granted.turn_id == "one-id-consent#2"
    assert store.get("one-id-consent").payload["turn_id"] == "one-id-consent#2"

    screen = new_session("one-id-screen", consent=False)
    assert screen.grant_consent("screen", turn_id="one-id-screen#1").turn_id == "one-id-screen#1"


def test_the_locale_carries_the_language_markers():
    markers = default_locale().get("language_markers") or {}
    assert markers.get("version"), "the markers carry no version"
    assert markers.get("words") and markers.get("suffixes")
