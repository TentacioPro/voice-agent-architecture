"""Reviewers see stored drafts with their call ID, turn trace, revision, and versions (D029, D045).

Drafts come from the Layer 3 draft store through its public API. Aadhaar and secrets are redacted in
everything the queue returns, even when the raw turn trace holds them. Bugs caught: no queue; a queue
missing the trace, revision, or versions; an Aadhaar number or a secret reaching the reviewer; a read
that leaves no audit row; other roles reading drafts.
"""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.session import GrievanceSession, TurnEvidence

from .conftest import SERVICE_TOKEN, headers

pytestmark = pytest.mark.layer4

AADHAAR_SPOKEN = "2345 6789 0123"
AADHAAR_DIGITS = re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")
SECRET = "sk_live_" + "Q" * 32
TEXT = f"Gandhipuram 3rd street streetlight eriyala, en aadhaar {AADHAAR_SPOKEN}"


@pytest.fixture
def queue_studio(make_studio, tmp_path):
    drafts = tmp_path / "drafts.db"
    s = make_studio(STUDIO_DRAFT_DB_PATH=str(drafts))
    call = s.client.post("/v1/calls", headers=headers("devi"), json={"agent_id": "civic-grievance", "test": True})
    # A Creator's test call; if the role is missing the draft still exists, so the queue checks fail on the queue.
    call_id = call.json()["call_id"] if call.status_code == 200 else "call_review_0001"

    store = SQLiteDraftStore(str(drafts))
    session = GrievanceSession(call_id, store=store)
    session.grant_consent(source="screen")
    asyncio.run(session.apply(TurnEvidence(text=TEXT, slot_readings={}), expected_revision=session.snapshot().revision))

    events = [
        {"seq": 1, "kind": "call_started", "at": 1.0, "data": {"providers": {}}},
        {"seq": 2, "kind": "message", "at": 2.0, "data": {"role": "user", "text": TEXT}},
        {"seq": 3, "kind": "decision", "at": 2.1, "data": {"kind": "flow_turn", "tts_text": "sari",
                                                         "debug": f"Authorization: Bearer {SERVICE_TOKEN}"}},
        {"seq": 4, "kind": "message", "at": 2.5, "data": {"role": "assistant", "text": f"noted {SECRET}"}},
    ]
    s.ingest(call_id, events)
    return s, call_id, store


def test_the_reviewer_queue_lists_stored_drafts_with_trace_revision_and_versions(queue_studio):
    s, call_id, store = queue_studio
    r = s.client.get("/v1/review/drafts", headers=headers("meena"))
    assert r.status_code == 200, r.text
    item = next(i for i in r.json()["items"] if i["call_id"] == call_id)
    stored = store.get(call_id)
    assert item["revision"] == stored.revision
    assert item["versions"] == stored.payload["versions"]
    detail = s.client.get(f"/v1/review/drafts/{call_id}", headers=headers("meena")).json()
    assert [t["n"] for t in detail["turns"]] and detail["turns"][0]["user_text"]
    assert detail["agent_version"]["revision"] == 1


def test_the_queue_redacts_aadhaar_and_secrets(queue_studio):
    s, call_id, _ = queue_studio
    responses = [s.client.get("/v1/review/drafts", headers=headers("meena")),
                 s.client.get(f"/v1/review/drafts/{call_id}", headers=headers("meena"))]
    for r in responses:
        assert r.status_code == 200, r.text
        body = r.text
        assert TEXT.split(",")[0] in json.dumps(r.json(), ensure_ascii=False), "the draft text is missing"
        assert not AADHAAR_DIGITS.search(body), "an Aadhaar number reached the reviewer"
        assert SERVICE_TOKEN not in body and SECRET not in body, "a secret reached the reviewer"


def test_reading_a_draft_is_audited(queue_studio):
    s, call_id, _ = queue_studio
    assert s.client.get(f"/v1/review/drafts/{call_id}", headers=headers("meena")).status_code == 200
    rows = [a for a in s.audit() if a["action"] == "review.read"]
    assert rows and rows[0]["actor"] == "meena" and rows[0]["target"] == call_id


@pytest.mark.parametrize("person", ["devi", "ravi", "kumar"])
def test_only_reviewers_read_the_queue(queue_studio, person):
    s, call_id, _ = queue_studio
    assert s.client.get("/v1/review/drafts", headers=headers(person)).status_code == 403
    assert s.client.get(f"/v1/review/drafts/{call_id}", headers=headers(person)).status_code == 403
