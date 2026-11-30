"""Shared fixtures for the Layer 3 acceptance checks. No lab, providers, or network."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest

from voice_runtime.workflow.civic.draft_store import DraftLifecycle, SQLiteDraftStore
from voice_runtime.workflow.civic.session import GrievanceSession, Snapshot, TurnEvidence


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.t = start

    def now(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def store(clock: FakeClock) -> SQLiteDraftStore:
    return SQLiteDraftStore(":memory:", clock=clock)


@pytest.fixture
def lifecycle(store: SQLiteDraftStore, clock: FakeClock) -> DraftLifecycle:
    return DraftLifecycle(store, clock=clock, grace_s=10.0)


@pytest.fixture
def new_session(store: SQLiteDraftStore) -> Callable[..., GrievanceSession]:
    def make(call_id: str = "call-1", *, consent: bool = True, classifier=None) -> GrievanceSession:
        s = GrievanceSession(call_id, store=store, classifier=classifier)
        if consent:
            s.grant_consent(source="screen")
        return s

    return make


def say(session: GrievanceSession, text: str, **readings) -> Snapshot:
    """One caller turn against the current revision."""
    ev = TurnEvidence(text=text, slot_readings=readings)
    return asyncio.run(session.apply(ev, expected_revision=session.snapshot().revision))


FILL_VALUES = {
    "location": "Coimbatore Gandhipuram 3rd street",
    "location_landmark": "near Gandhipuram bus stand",
    "contact_consent": "yes",
}


def fill_until_confirm(session: GrievanceSession, limit: int = 20) -> Snapshot:
    """Answer each asked field until the draft reaches the confirm step."""
    snap = session.snapshot()
    for _ in range(limit):
        if snap.next_goal.kind == "confirm":
            return snap
        assert snap.next_goal.kind in ("ask_field", "disambiguate"), snap.next_goal
        field = snap.next_goal.field
        snap = say(session, "", **{field: FILL_VALUES.get(field, f"test {field}")})
    raise AssertionError(f"draft never reached confirm: {snap.next_goal}")
