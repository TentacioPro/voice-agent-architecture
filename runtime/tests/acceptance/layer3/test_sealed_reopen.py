"""A sealed draft reopens only on an explicit correction (D042 amendment, 2026-11-30).

An explicit correction is a correction verb from the locale data ("thappu", "maathunga", "wrong", or
their Tamil-script forms) together with a new field value. Reopening bumps the revision, clears the
confirmations, and returns to the confirm step.

Bugs caught: a polite closing ("nandri, vera onnum illa") or a bare "illa"/"no" reopens a sealed
draft; a negation with a stray value rewrites the sealed draft; a correction verb with nothing new
bumps the revision and unseals it; the correction verbs are hard-coded instead of locale data; a
reopened draft skips the read-back and stays sealed or jumps back to field questions.
"""

from __future__ import annotations

import copy

import pytest

from voice_runtime.workflow.civic.session import GrievanceSession, default_locale

from .conftest import fill_until_confirm, say

pytestmark = pytest.mark.layer3

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"
NEW_PLACE = "Coimbatore Peelamedu 2nd street"


def seal(s: GrievanceSession):
    say(s, OPENING)
    snap = fill_until_confirm(s)
    s.confirm(snap.revision, source="spoken")
    done = s.confirm(snap.revision, source="spoken")
    assert done.confirmation.sealed
    return done


def values(snap):
    return {k: f.value for k, f in snap.fields.items()}


def assert_untouched(after, done):
    assert after.revision == done.revision
    assert after.confirmation.sealed
    assert values(after) == values(done)
    assert after.next_goal.kind == "closing"


@pytest.mark.parametrize("text", ["nandri, vera onnum illa", "illa", "no", "இல்ல", "illa nandri"])
def test_a_negation_alone_never_reopens(new_session, text):
    s = new_session("no-reopen")
    done = seal(s)
    assert_untouched(say(s, text), done)


@pytest.mark.parametrize("text", ["illa, Peelamedu-la", "no, Peelamedu", "இல்ல, Peelamedu"])
def test_a_negation_with_a_new_value_never_reopens(new_session, text):
    s = new_session("negation-value")
    done = seal(s)
    assert_untouched(say(s, text, location=NEW_PLACE), done)


@pytest.mark.parametrize("text", ["thappu", "wrong", "maathunga", "தப்பு"])
def test_a_correction_verb_with_nothing_new_never_reopens(new_session, text):
    s = new_session("verb-only")
    done = seal(s)
    assert_untouched(say(s, text), done)


def test_a_correction_verb_repeating_the_same_value_never_reopens(new_session):
    s = new_session("same-value")
    done = seal(s)
    location = done.fields["location"].value
    assert_untouched(say(s, "thappu", location=location), done)


@pytest.mark.parametrize(
    "text",
    ["thappu, Peelamedu-la", "location maathunga, Peelamedu", "wrong, it is Peelamedu", "தப்பு, Peelamedu", "மாத்துங்க Peelamedu"],
)
def test_a_correction_verb_with_a_new_value_reopens_to_confirm(new_session, text):
    s = new_session("reopen")
    done = seal(s)
    after = say(s, text, location=NEW_PLACE)
    assert after.revision > done.revision
    assert not after.confirmation.sealed
    assert after.confirmation.spoken == 0 and after.confirmation.screen == 0
    assert after.next_goal.kind == "confirm"
    assert "Peelamedu" in after.fields["location"].value
    assert after.fields["location"].status != "confirmed"


def test_a_reopened_draft_seals_again_on_its_new_revision(new_session, store):
    s = new_session("reseal")
    done = seal(s)
    after = say(s, "thappu, Peelamedu-la", location=NEW_PLACE)
    s.confirm(after.revision, source="spoken")
    again = s.confirm(after.revision, source="spoken")
    assert again.confirmation.sealed
    assert again.revision == after.revision != done.revision
    assert store.get("reseal").sealed


def test_correction_verbs_are_locale_data(store):
    cfg = copy.deepcopy(default_locale())
    cfg["correction_verbs"] = ["galat"]
    s = GrievanceSession("locale-verbs", store=store, locale_cfg=cfg)
    s.grant_consent(source="screen")
    done = seal(s)
    assert_untouched(say(s, "thappu, Peelamedu-la", location=NEW_PLACE), done)
    after = say(s, "galat, Peelamedu-la", location=NEW_PLACE)
    assert after.revision > done.revision
    assert after.next_goal.kind == "confirm"


def test_the_active_locale_lists_its_correction_verbs():
    verbs = {v.casefold() for v in default_locale().get("correction_verbs", [])}
    assert {"thappu", "maathunga", "wrong", "தப்பு", "மாத்துங்க"} <= verbs
    assert not verbs & {"illa", "illai", "no", "இல்ல", "இல்லை"}
