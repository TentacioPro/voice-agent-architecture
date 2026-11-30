"""Live emergencies whose wording looks negated or past, the follow-up after a suppression, and the
approved Tanglish hazard phrases.

Bugs caught: a negator anywhere near the hazard word ("no no fire is spreading", "fire engine illa,
veedu eriyudhu"), a bare "was", or "is out" (of control) suppresses a live emergency; a suppressed
mention clears silently instead of asking whether there is danger now; continuing after guidance keeps
the old trigger; a consent answer that reports danger is treated only as a consent answer.
"""

from __future__ import annotations

import pytest

from voice_runtime.workflow.civic.session import default_locale

from .conftest import say

pytestmark = pytest.mark.layer3

LIVE_DESPITE_WORDING = [
    ("en-out-of-control", "There was a fire and it is out of control"),
    ("en-no-no", "no no fire is spreading to the next house"),
    ("tanglish-engine-illa", "fire engine illa, veedu eriyudhu"),
    ("ta-no-one-to-douse", "தீ அணைக்க யாரும் இல்ல"),
]


@pytest.mark.parametrize(("case", "text"), LIVE_DESPITE_WORDING, ids=[c[0] for c in LIVE_DESPITE_WORDING])
def test_live_danger_is_not_suppressed_by_nearby_negators_or_was(new_session, case, text):
    v = say(new_session(f"live-{case}"), text).emergency
    assert v.triggered, v
    assert v.priority == "P0" and v.new_this_turn


def test_a_suppressed_mention_asks_whether_there_is_danger_now(new_session):
    s = new_session("check")
    snap = say(s, "fire illa, street light dhaan problem")
    assert not snap.emergency.triggered and snap.emergency.suppressed == "negated"
    assert snap.next_goal.kind == "check_danger"
    assert snap.next_goal.speech == "template"


def test_yes_to_the_danger_check_triggers_and_no_clears_it(new_session):
    s = new_session("check-yes")
    say(s, "pona vaaram fire aachu, ippo illa, kuppai mattum irukku")
    assert say(s, "aama").emergency.triggered

    t = new_session("check-no")
    say(t, "fire illa, street light dhaan problem")
    snap = say(t, "illa")
    assert not snap.emergency.triggered
    assert snap.next_goal.kind != "check_danger"


def test_new_this_turn_marks_only_the_triggering_turn(new_session):
    s = new_session("new-turn")
    assert say(s, "வீட்டுல தீ பிடிச்சு எரியுது").emergency.new_this_turn
    later = say(s, "Coimbatore Gandhipuram")
    assert later.emergency.triggered and not later.emergency.new_this_turn


def test_continue_after_emergency_clears_the_trigger(new_session):
    s = new_session("clear")
    say(s, "வீட்டுல தீ பிடிச்சு எரியுது")
    snap = s.continue_after_emergency()
    assert not snap.emergency.triggered
    assert snap.next_goal.kind not in ("emergency_hold", "check_danger")


def test_a_consent_answer_that_reports_danger_runs_the_emergency_check_first(new_session):
    s = new_session("consent-danger", consent=False)
    snap = s.answer_consent("ஆமா, வீட்டுல தீ பிடிச்சு எரியுது")
    assert snap.emergency.triggered
    assert snap.next_goal.kind == "emergency_hold"


def test_emergency_hold_comes_before_the_consent_question(new_session):
    snap = say(new_session("hold-first", consent=False), "வீட்டுல தீ பிடிச்சு எரியுது")
    assert snap.next_goal.kind == "emergency_hold"
    assert snap.draft_id is None


# The six Tanglish electrical-hazard phrases approved as locale vocabulary (D045): each triggers on a
# live-danger sentence and not on a non-danger sentence that uses the same words.
PAIRED = [
    ("current kambi", "current kambi aruthu road-la kidakku", "current kambi illa, streetlight mattum eriyala"),
    ("kambi keela", "kambi keela vizhundhirukku, pakkathula pasanga irukanga",
     "nethu kambi keela vizhundhuchu, ippo EB sari pannitanga"),
    ("wire keezha", "wire keezha kidakku, spark varudhu", "wire keezha illa, pole mela dhaan irukku"),
    ("shock adikkuthu", "switch thotta shock adikkuthu", "shock adikkuthu illa, switch sari aayiduchu"),
    ("shock adikuthu", "gate-la shock adikuthu, kuzhandhainga irukanga",
     "pona vaaram gate-la shock adikuthu, ippo sari aayiduchu"),
    ("shock adikudhu", "pole-la shock adikudhu", "shock adikudhu illa, meter dhaan odala"),
]


def test_each_approved_phrase_is_locale_vocabulary():
    rule = next(r for r in default_locale()["emergency_rules"] if r["code"] == "P0_ELECTRICAL_HAZARD")
    assert {p for p, _, _ in PAIRED} <= set(rule["keywords"])


@pytest.mark.parametrize(("phrase", "live", "calm"), PAIRED, ids=[p[0].replace(" ", "-") for p in PAIRED])
def test_approved_hazard_phrase_is_paired(new_session, phrase, live, calm):
    hit = say(new_session(f"pair-live-{phrase}"), live).emergency
    assert hit.triggered and hit.rule_code == "P0_ELECTRICAL_HAZARD", hit
    miss = say(new_session(f"pair-calm-{phrase}"), calm).emergency
    assert not miss.triggered, miss
    assert miss.suppressed in ("negated", "past")


def test_suppression_wording_lives_in_locale_data():
    words = default_locale()["emergency_language"]
    for key in ("negation_after", "negation_before", "past_markers", "over_markers", "still_markers"):
        assert words[key], key
    assert not {"was", "were", "had", "is out"} & set(words["past_markers"] + words["over_markers"])
