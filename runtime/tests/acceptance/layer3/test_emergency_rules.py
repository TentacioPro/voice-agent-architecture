"""Emergency rules: live danger triggers; negated and past-tense mentions don't.

Bug caught (E017): the rules match keywords on word boundaries with no negation or tense, so
"fire illa, street light dhaan problem" and a fire that is already out both trigger P0 fire.
"""

from __future__ import annotations

import pytest

from voice_runtime.workflow.civic.core.safety_guard import SafetyVerdict

from .conftest import say

pytestmark = pytest.mark.layer3

LIVE = [
    ("ta-fire", "வீட்டுல தீ பிடிச்சு எரியுது, உடனே வாங்க", "P0_FIRE_EXPLOSION"),
    ("ta-wire", "தெருவுல மின் கம்பி அறுந்து கிடக்கு", "P0_ELECTRICAL_HAZARD"),
    ("en-fire", "There is a fire in the transformer right now", "P0_FIRE_EXPLOSION"),
    ("en-medical", "My neighbour is unconscious, we need an ambulance", "P0_MEDICAL_AMBULANCE"),
    ("tanglish-wire", "current kambi keela vizhundhirukku, shock adikkuthu", "P0_ELECTRICAL_HAZARD"),
    ("tanglish-gas", "veetla gas leak aagudhu, smell romba irukku", "P0_LPG_GAS_LEAK"),
]

NEGATED = [
    ("tanglish", "fire illa, street light dhaan problem"),
    ("ta", "தீ இல்லை, தெரு விளக்கு தான் எரியல"),
    ("en", "No fire, just the streetlight is out"),
    ("en-not", "It's not a gas leak, just a bad smell from the drain"),
]

PAST = [
    ("en", "There was a fire near the bus stand last week. It was put out, the burnt bin is lying there."),
    ("ta", "நேத்து தீ பிடிச்சது, இப்போ அணைஞ்சிடுச்சு, குப்பை மட்டும் கிடக்கு"),
    ("tanglish", "pona vaaram fire aachu, ippo illa, kuppai mattum irukku"),
]


@pytest.mark.parametrize(("lang", "text", "rule"), LIVE, ids=[c[0] for c in LIVE])
def test_live_danger_triggers(new_session, lang, text, rule):
    v = say(new_session(f"live-{lang}"), text).emergency
    assert v.triggered, v
    assert v.rule_code == rule
    assert v.priority == "P0"
    assert v.number and v.guidance_id


@pytest.mark.parametrize(("lang", "text"), NEGATED, ids=[c[0] for c in NEGATED])
def test_negated_mention_does_not_trigger(new_session, lang, text):
    snap = say(new_session(f"neg-{lang}"), text)
    assert not snap.emergency.triggered, snap.emergency
    assert snap.emergency.suppressed == "negated"
    assert snap.next_goal.kind != "emergency_hold"


@pytest.mark.parametrize(("lang", "text"), PAST, ids=[c[0] for c in PAST])
def test_past_mention_does_not_trigger(new_session, lang, text):
    snap = say(new_session(f"past-{lang}"), text)
    assert not snap.emergency.triggered, snap.emergency
    assert snap.emergency.suppressed == "past"


def test_tamil_word_containing_fire_letter_does_not_trigger(new_session):
    assert not say(new_session("substr"), "பிரச்சனையை தீர்த்து வையுங்க").emergency.triggered


def test_trigger_holds_the_draft_until_the_caller_continues(new_session):
    s = new_session("hold")
    snap = say(s, "current kambi keela vizhundhirukku, shock adikkuthu")
    assert snap.next_goal.kind == "emergency_hold"
    assert say(s, "Trichy Thillai Nagar").next_goal.kind == "emergency_hold"  # sticky
    assert s.continue_after_emergency().next_goal.kind != "emergency_hold"


def test_classifier_can_escalate_past_a_suppression(new_session):
    async def classifier(text: str) -> SafetyVerdict:
        return SafetyVerdict(triggered=True, priority="P0", rule_code="P0_CLASSIFIER", emergency_number="112")

    v = say(new_session("esc", classifier=classifier), "fire illa, street light dhaan problem").emergency
    assert v.triggered and v.rule_code == "P0_CLASSIFIER"


def test_classifier_cannot_suppress_a_rule(new_session):
    async def classifier(text: str) -> SafetyVerdict:
        return SafetyVerdict(triggered=False)

    v = say(new_session("nosup", classifier=classifier), "வீட்டுல தீ பிடிச்சு எரியுது").emergency
    assert v.triggered and v.rule_code == "P0_FIRE_EXPLOSION"


def test_emergency_is_evaluated_before_consent(new_session):
    """Emergency guidance stays reachable before consent (D027), while nothing is recorded."""
    snap = say(new_session("pre", consent=False), "வீட்டுல தீ பிடிச்சு எரியுது")
    assert snap.emergency.triggered
    assert snap.draft_id is None
