"""Scripted fallback prompts: one data table per language profile, read-back from the session's fields.

Bugs caught: a goal with no template (Layer 2 would fall silent when the LLM misses its deadline); a
template that leaves a `{placeholder}` unfilled; English words in a Tamil call; a read-back built from
anything other than the session's own fields; a fact the reply may speak with no label in the call's
language, or the caller's raw words treated as grounding.
"""

from __future__ import annotations

import re

import pytest

from voice_runtime.workflow.civic.session import Goal

from .conftest import fill_until_confirm, say

pytestmark = pytest.mark.layer3

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"
LATIN = re.compile(r"[A-Za-z]")


@pytest.fixture
def new_session(store):
    """Like the shared fixture, with the call's language profile."""
    from voice_runtime.workflow.civic.session import GrievanceSession

    def make(call_id: str, *, consent: bool = True, language: str = "ta") -> GrievanceSession:
        s = GrievanceSession(call_id, store=store, language=language)
        if consent:
            s.grant_consent(source="screen")
        return s

    return make


def _sessions(new_session, language):
    """One session parked at each goal kind."""
    out = {}
    s = new_session(f"consent-{language}", consent=False, language=language)
    out["consent"] = s
    s = new_session(f"issue-{language}", language=language)
    out["ask_field"] = s
    s = new_session(f"disamb-{language}", language=language)
    say(s, "bus stand pakkathula kuppai romba irukku")
    out["disambiguate"] = s
    s = new_session(f"confirm-{language}", language=language)
    say(s, OPENING)
    fill_until_confirm(s)
    out["confirm"] = s
    s = new_session(f"closing-{language}", language=language)
    say(s, OPENING)
    snap = fill_until_confirm(s)
    s.confirm(snap.revision, "spoken")
    s.confirm(snap.revision, "spoken")
    out["closing"] = s
    s = new_session(f"hold-{language}", language=language)
    say(s, "வீட்டுல தீ பிடிச்சு எரியுது")
    out["emergency_hold"] = s
    s = new_session(f"check-{language}", language=language)
    say(s, "fire illa, street light dhaan problem")
    out["check_danger"] = s
    return out


@pytest.mark.parametrize("language", ["ta", "en"])
def test_every_goal_kind_renders_a_complete_prompt(new_session, language):
    sessions = _sessions(new_session, language)
    for kind, s in sessions.items():
        snap = s.snapshot()
        assert snap.next_goal.kind == kind, (kind, snap.next_goal)
        assert snap.next_goal.template_id, kind
        text = s.fallback_prompt(snap.next_goal)
        assert text.strip(), kind
        assert "{" not in text and "}" not in text, (kind, text)
        if language == "ta":
            spoken = text.replace(snap.draft_id or "\0", "")
            assert not LATIN.search(spoken), (kind, text)


def test_read_back_comes_from_the_sessions_fields(new_session):
    s = new_session("readback", language="ta")
    say(s, OPENING)
    snap = fill_until_confirm(s)
    text = s.fallback_prompt(snap.next_goal)
    labels = {f.key: f.labels for f in snap.speakable_facts}
    assert labels["issue"]["ta"] in text
    assert labels["local_body"]["ta"] in text


def test_exact_speech_goals_are_templated(new_session):
    sessions = _sessions(new_session, "ta")
    for kind in ("consent", "confirm", "closing", "emergency_hold", "check_danger"):
        assert sessions[kind].snapshot().next_goal.speech == "template", kind
    assert sessions["ask_field"].snapshot().next_goal.speech == "llm"


def test_every_schema_field_has_a_template_in_every_profile(new_session):
    from voice_runtime.workflow.civic.research import load_research

    s = new_session("fields", language="ta")
    for slot in sorted({a["slot"] for i in load_research().intents for a in i["ask"]} | {"issue", "location_landmark"}):
        for language in ("ta", "en"):
            text = s.fallback_prompt(Goal("ask_field", slot), language=language)
            assert text and "{" not in text, (slot, language)
            if language == "ta":
                assert not LATIN.search(text), (slot, text)


def test_speakable_facts_carry_labels_and_grounding(new_session):
    snap = say(new_session("facts"), OPENING)
    facts = {f.key: f for f in snap.speakable_facts}
    for key in ("issue", "district", "local_body"):
        assert facts[key].grounding, key
        assert facts[key].labels.get("ta") and facts[key].labels.get("en"), key
        assert not LATIN.search(facts[key].labels["ta"]), (key, facts[key].labels)
    for key in ("location_spoken", "issue_detail"):
        if key in facts:
            assert not facts[key].grounding, key
