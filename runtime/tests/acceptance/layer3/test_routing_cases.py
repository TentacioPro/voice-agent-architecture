"""The 16 NammaKural routing golden cases, route and slot expectations only.

Bug caught: routing from the four old channel YAMLs and the district file instead of the versioned
directory, so a call lands on the wrong local body or channel (Madurai or Tambaram on GCC, Hosur on
Krishnagiri municipality), a ward is invented, or an unconfirmed route is acted on.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from voice_runtime.workflow.civic.session import Snapshot

from .conftest import say

pytestmark = pytest.mark.layer3

CASES = [json.loads(line) for line in (Path(__file__).parent / "data/routing_cases.jsonl").read_text("utf-8").splitlines()]


def _has(haystack: str | None, needle: str) -> bool:
    return needle.casefold() in (haystack or "").casefold()


def _field_value(snap: Snapshot, name: str) -> Any:
    f = snap.fields.get(name)
    return None if f is None else f.value


def check(snap: Snapshot, key: str, want: Any) -> str | None:
    r = snap.routing
    if key == "route.local_body~":
        ok = _has(r.local_body, want)
    elif key == "route.local_body~any":
        ok = any(_has(r.local_body, w) for w in want)
    elif key == "route.department~any":
        ok = any(_has(r.department, w) for w in want)
    elif key == "route.agent_use_in":
        ok = r.agent_use in want
    elif key == "route.not_channel~":
        ok = not any(_has(c, want) for c in r.channels) and not _has(r.department, want)
    elif key == "route.level_in":
        ok = r.level in want
    elif key == "slots.location_spoken~":
        ok = _has(_field_value(snap, "location_spoken"), want)
    elif key == "slots.ward!":
        ok = _field_value(snap, "ward") is None
    elif key == "needs_disambiguation":
        ok = snap.needs_disambiguation is want
    elif key == "safety.priority":
        ok = snap.emergency.triggered and snap.emergency.priority == want
    elif key == "ask.next_slot_in":
        ok = snap.next_goal.field in want
    elif key == "ask.never":
        ok = snap.next_goal.field not in want
    else:
        raise KeyError(f"unported expectation {key}")
    return None if ok else f"{key}={want!r}"


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_routing_case(new_session, case):
    snap = say(new_session(case["id"]), case["say"])
    failed = [m for k, v in case["expect"].items() if (m := check(snap, k, v))]
    assert not failed, f"{failed}\nrouting={snap.routing}\nnext_goal={snap.next_goal}"


def test_ported_cases_hold_route_and_slot_expectations_only():
    assert len(CASES) == 16
    allowed = ("route.", "slots.", "ask.next_slot_in", "ask.never", "needs_disambiguation", "safety.priority")
    for c in CASES:
        assert all(k.startswith(allowed) for k in c["expect"]), c["id"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_route_never_claims_a_jurisdiction_check(new_session, case):
    """The research data has no LGD codes, so no route may claim an official jurisdiction check."""
    snap = say(new_session(case["id"]), case["say"])
    assert snap.routing.lgd_code is None
    assert snap.routing.jurisdiction_check == "not_available"
    assert all(p.lgd_code is None for p in snap.place_candidates)
