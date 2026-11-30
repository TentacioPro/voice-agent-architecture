"""A negation plus a value that differs from the sealed one reopens to confirm (D042 amendment, 2026-11-30).

Replaces the retired `test_a_negation_with_a_new_value_never_reopens`. "illa/no alone" means a
negation with no new value. A negation ("illa", "no", "இல்ல") or a correction verb, with a value that
differs from the sealed value, reopens the draft at the confirm step. A bare negation stays sealed, and
so does a negation that repeats the sealed value.

Bugs caught: a caller who says "illa, Peelamedu-la" after the seal is ignored and the wrong location
is filed; "no, <the same place>" bumps the revision and unseals a correct draft; a bare negation from
the locale data reopens the draft.
"""

from __future__ import annotations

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


@pytest.mark.parametrize("text", ["illa, Peelamedu-la", "no, Peelamedu", "இல்ல, Peelamedu"])
def test_a_negation_with_a_different_value_reopens_to_confirm(new_session, text):
    s = new_session("negation-reopen")
    done = seal(s)
    assert "Peelamedu" not in done.fields["location"].value  # the sealed location differs
    after = say(s, text, location=NEW_PLACE)
    assert after.revision > done.revision
    assert not after.confirmation.sealed
    assert after.confirmation.spoken == 0 and after.confirmation.screen == 0
    assert after.next_goal.kind == "confirm"
    assert "Peelamedu" in after.fields["location"].value


def test_a_negation_repeating_the_sealed_value_stays_sealed(new_session):
    s = new_session("negation-same")
    done = seal(s)
    sealed_location = done.fields["location"].value
    assert_untouched(say(s, f"no, {sealed_location}", location=sealed_location), done)


def test_every_bare_negation_in_the_locale_stays_sealed(new_session):
    negations = default_locale().get("reopen_negations", [])
    assert {"illa", "no", "இல்ல"} <= {n.casefold() for n in negations}
    for i, word in enumerate(negations):
        s = new_session(f"bare-{i}")
        done = seal(s)
        assert_untouched(say(s, word), done)
