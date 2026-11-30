"""A sealed draft is frozen, and the seal exists only once it is saved.

Bugs caught: a "thank you" after the seal re-reads the words, bumps the revision, and silently unseals
the draft; a vague later mention ("Coimbatore") replaces the precise location the caller gave; a seal
whose save failed still looks receipt-ready, so the closing receipt would be spoken for a draft that
was never stored.
"""

from __future__ import annotations

import pytest

from voice_runtime.workflow.civic.session import DraftSaveFailed

from .conftest import fill_until_confirm, say

pytestmark = pytest.mark.layer3

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


def sealed(new_session):
    s = new_session("sealed")
    say(s, OPENING)
    snap = fill_until_confirm(s)
    s.confirm(snap.revision, source="spoken")
    done = s.confirm(snap.revision, source="spoken")
    assert done.confirmation.sealed
    return s, done


@pytest.mark.parametrize("text", ["நன்றி", "thank you", "ok bye", "Coimbatore-la streetlight", "sari"])
def test_turns_after_the_seal_change_nothing(new_session, text):
    s, done = sealed(new_session)
    after = say(s, text)
    assert after.revision == done.revision
    assert after.confirmation.sealed
    assert {k: f.value for k, f in after.fields.items()} == {k: f.value for k, f in done.fields.items()}
    assert after.next_goal.kind == "closing"


def test_a_vaguer_mention_never_replaces_a_precise_location(new_session):
    s = new_session("precise")
    first = say(s, OPENING)
    assert first.fields["location"].status == "valid"
    later = say(s, "Coimbatore-la thaan")
    assert later.fields["location"].value == first.fields["location"].value
    assert later.fields["location_spoken"].value == first.fields["location_spoken"].value


class _FailingStore:
    """Wraps the real store; fails every save once armed."""

    def __init__(self, inner):
        self.inner, self.armed = inner, False

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def save_revision(self, *a, **kw):
        if self.armed:
            raise OSError("disk full")
        return self.inner.save_revision(*a, **kw)


def test_a_failed_save_leaves_no_seal(store):
    from voice_runtime.workflow.civic.session import GrievanceSession

    failing = _FailingStore(store)
    s = GrievanceSession("save-fails", store=failing)
    s.grant_consent(source="screen")
    say(s, OPENING)
    snap = fill_until_confirm(s)
    s.confirm(snap.revision, source="spoken")
    failing.armed = True
    with pytest.raises(DraftSaveFailed):
        s.confirm(snap.revision, source="spoken")
    after = s.snapshot()
    assert not after.confirmation.sealed
    assert after.next_goal.kind == "confirm"
    assert not store.get("save-fails").sealed
