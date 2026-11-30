"""Anyone who authored any revision since the last published version is an editor and may not publish it.

Bugs caught: only the target revision's author counted as an editor; an author of an earlier unpublished
revision publishing a later one built after it; editors never reset after a publish; an author re-publishing
their own older revision that was never approved.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.layer4


def test_an_author_of_any_revision_since_the_last_publish_is_an_editor(studio):
    studio.approved_revision()
    studio.revision("asha")
    latest = studio.revision("devi")
    studio.run_suites("devi", latest)

    blocked = studio.publish("asha", latest)
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["error"]["code"] == "publisher_edited"
    assert studio.publish("ravi", latest).status_code == 200


def test_editors_reset_after_a_publish(studio):
    studio.approved_revision()
    studio.revision("asha")
    middle = studio.revision("devi")
    studio.run_suites("devi", middle)
    assert studio.publish("ravi", middle).status_code == 200

    after = studio.revision("devi")
    studio.run_suites("devi", after)
    r = studio.publish("asha", after)
    assert r.status_code == 200, r.text


def test_an_author_cannot_publish_their_own_older_unapproved_revision(studio):
    studio.approved_revision()
    own = studio.revision("asha")
    later = studio.revision("devi")
    studio.run_suites("devi", later)
    assert studio.publish("ravi", later).status_code == 200

    studio.run_suites("asha", own)
    r = studio.publish("asha", own)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "publisher_edited"
