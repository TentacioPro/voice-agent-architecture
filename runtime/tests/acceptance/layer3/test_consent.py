"""Consent belongs to the session.

Bugs caught: the prototype's word list accepts "சொல்லுங்க" (go ahead) as a yes; a turn before consent
is recorded; a refusal leaves the draft or its revisions behind; an unclear answer is taken as an answer.
"""

from __future__ import annotations

import pytest

from .conftest import say

pytestmark = pytest.mark.layer3

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


def test_nothing_is_stored_before_consent(new_session, store):
    s = new_session("pre", consent=False)
    snap = say(s, OPENING)
    assert snap.consent == "pending"
    assert snap.next_goal.kind == "consent"
    assert snap.draft_id is None
    assert all(f.status == "missing" for f in snap.fields.values())
    assert store.dump_rows() == {"drafts": [], "revisions": [], "finalizations": []}


@pytest.mark.parametrize("answer", ["சொல்லுங்க", "சொல்லுங்க, என்ன வேணும்?", "solunga"])
def test_go_ahead_is_not_consent(new_session, store, answer):
    s = new_session("go-ahead", consent=False)
    snap = s.answer_consent(answer)
    assert snap.consent == "pending"
    assert snap.next_goal.kind == "consent"
    assert store.count_drafts("go-ahead") == 0


@pytest.mark.parametrize("answer", ["hmm, enna?", "yes no", "ஆமா இல்ல", "", "wait"])
def test_ambiguous_answer_asks_again(new_session, answer):
    s = new_session("ambiguous", consent=False)
    snap = s.answer_consent(answer)
    assert snap.consent == "pending"
    assert snap.next_goal.kind == "consent"


@pytest.mark.parametrize("answer", ["ஆமா", "ஆமாம்", "சரி", "yes", "okay", "aama", "சம்மதம்"])
def test_clear_yes_grants_consent(new_session, store, answer):
    s = new_session("yes", consent=False)
    snap = s.answer_consent(answer)
    assert snap.consent == "granted"
    assert snap.next_goal.kind != "consent"
    assert say(s, OPENING).draft_id is not None


@pytest.mark.parametrize("answer", ["வேண்டாம்", "இல்ல", "no", "venam"])
def test_refusal_at_the_start_records_nothing(new_session, store, answer):
    s = new_session("refuse", consent=False)
    snap = s.answer_consent(answer)
    assert snap.consent == "refused"
    say(s, OPENING)
    assert store.count_drafts("refuse") == 0
    assert store.dump_rows() == {"drafts": [], "revisions": [], "finalizations": []}


def test_refusal_mid_call_wipes_the_session_and_its_draft(new_session, store):
    s = new_session("wipe")
    before = say(s, OPENING)
    assert store.count_drafts("wipe") == 1

    snap = s.withdraw_consent()
    assert snap.consent == "refused"
    assert snap.draft_id is None
    assert all(f.status == "missing" for f in snap.fields.values())
    assert store.count_drafts("wipe") == 0
    assert not any(r["draft_id"] == before.draft_id for r in store.dump_rows()["revisions"])

    say(s, OPENING)  # nothing is recorded after a refusal
    assert store.count_drafts("wipe") == 0


# Added 2026-11-30 (audit): phrases that only mean "go ahead" are not consent.
@pytest.mark.parametrize("answer", ["சரி சொல்லுங்க", "ok sollunga", "sari pannunga", "hmm ok"])
def test_go_ahead_with_a_yes_word_still_asks_again(new_session, store, answer):
    s = new_session("go-ahead-yes", consent=False)
    snap = s.answer_consent(answer)
    assert snap.consent == "pending"
    assert snap.next_goal.kind == "consent"
    assert store.count_drafts("go-ahead-yes") == 0


def test_consent_words_live_in_locale_data():
    from voice_runtime.workflow.civic.session import default_locale

    words = default_locale()["consent_words"]
    assert words["yes"] and words["no"] and words["go_ahead"]
    assert "சொல்லுங்க" in words["go_ahead"] and "சொல்லுங்க" not in words["yes"]
    affirmative = set(default_locale()["affirmative_phrases"])
    assert not {"pannunga", "பண்ணுங்க", "go ahead"} & affirmative
