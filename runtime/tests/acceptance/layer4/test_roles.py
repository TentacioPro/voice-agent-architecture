"""Four roles, and a Publisher never publishes a revision they edited (D029).

Bugs caught: tokens that carry no person, so separation cannot be checked; the old viewer/operator/admin
ladder still granting access; one role doing another's job; the author of a revision publishing it;
a later edit riding on an earlier approval.
"""

from __future__ import annotations

import hashlib

import pytest

from .conftest import AGENT, headers, token

pytestmark = pytest.mark.layer4


def test_a_token_names_a_person_and_their_roles(studio):
    r = studio.client.get("/v1/me", headers=headers("asha"))
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["subject"] == "asha"
    assert sorted(me["roles"]) == ["creator", "publisher"]


def test_the_old_role_ladder_grants_nothing(make_studio):
    legacy = f"admin:{hashlib.sha256(token('ravi').encode()).hexdigest()}"
    s = make_studio(STUDIO_OPERATOR_TOKENS=legacy)
    assert s.client.post(f"/v1/agents/{AGENT}/publish", headers=headers("ravi"), json={"revision": 1}).status_code in (401, 503)
    assert s.client.post(f"/v1/agents/{AGENT}/rollback", headers=headers("ravi"),
                         json={"revision": 1, "reason": "x"}).status_code in (401, 503)


@pytest.mark.parametrize(("person", "action"), [
    ("ravi", "create"), ("meena", "create"), ("kumar", "create"),
    ("devi", "publish"), ("meena", "publish"), ("kumar", "publish"),
])
def test_each_role_is_refused_the_others_actions(studio, person, action):
    if action == "create":
        r = studio.new_version(person)
    else:
        r = studio.publish(person, 1)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "forbidden"


def test_a_publisher_cannot_publish_a_revision_they_authored(studio):
    r = studio.new_version("asha")
    assert r.status_code == 200, r.text
    rev = r.json()["revision"]
    studio.run_suites("asha", rev)

    own = studio.publish("asha", rev)
    assert own.status_code == 403, own.text
    assert own.json()["error"]["code"] == "publisher_edited"

    other = studio.publish("ravi", rev)
    assert other.status_code == 200, other.text
    assert other.json()["published_revision"] == rev


def test_a_later_edit_needs_fresh_approval(studio):
    approved = studio.approved_revision()
    r = studio.new_version("devi", note="edit after approval")
    assert r.status_code == 200, r.text
    edited = r.json()["revision"]

    agent = studio.client.get(f"/v1/agents/{AGENT}", headers=headers("ravi")).json()
    assert agent["published_revision"] == approved
    blocked = studio.publish("ravi", edited)
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "gate_failed"
