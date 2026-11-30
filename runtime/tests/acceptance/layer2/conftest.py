"""Shared harness for the Layer 2 turn checks: a real Layer 3 session, the turn runner, and fake providers.
No lab, providers, or network. Deadlines and data versions come from the pinned release and the data."""

from __future__ import annotations

import socket
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from voice_runtime.voice.definition import AgentDefinition, CallPin, RuntimeRelease, pin_call
from voice_runtime.voice.turn.emergency import EmergencyAudio
from voice_runtime.voice.turn.guards import FilingGuard, GroundingGuard
from voice_runtime.voice.turn.playback import PlaybackGate
from voice_runtime.voice.turn.runner import TurnRunner
from voice_runtime.voice.turn.trace import TurnTrace
from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.session import GrievanceSession, Snapshot, TurnEvidence

from .fakes import FakeReader, FakeSynth, FakeWorder, RecordingSink

FILL = {
    "issue": "streetlight not burning",
    "location": "Coimbatore Gandhipuram 3rd street",
    "location_landmark": "near Gandhipuram bus stand",
    "contact_consent": "yes",
}


@dataclass
class Harness:
    session: GrievanceSession
    runner: TurnRunner
    pin: CallPin
    gate: PlaybackGate
    sink: RecordingSink
    reader: Any
    worder: Any
    synth: Any
    trace: TurnTrace

    @property
    def deadlines(self):
        return self.pin.release.deadlines

    def template(self, snap: Snapshot | None = None) -> str:
        """The exact template for the current goal, from Layer 3."""
        snap = snap or self.session.snapshot()
        return self.session.fallback_prompt(snap.next_goal)


@pytest.fixture
def store() -> SQLiteDraftStore:
    return SQLiteDraftStore(":memory:")


@pytest.fixture
def release() -> RuntimeRelease:
    return RuntimeRelease("rel-lab-1", providers={"stt": "fake", "llm": "fake", "tts": "fake"})


@pytest.fixture
def make(store, release) -> Callable[..., Harness]:
    def build(
        *, call_id: str = "call-l2", level: str = "guided", reader=None, worder=None, synth=None,
        emergency_audio: EmergencyAudio | None = None, resolve: Callable[[], AgentDefinition] | None = None,
        **runner_options: Any,
    ) -> Harness:
        pin = pin_call(call_id, release, resolve or (lambda: AgentDefinition("civic-ta", "v1", level=level)))
        session = GrievanceSession(call_id, store=store, agent_version=pin.definition.version,
                                   language=pin.definition.language)
        sink = RecordingSink()
        gate = PlaybackGate(sink)
        trace = TurnTrace(pin, sink.clock)
        h = Harness(session, None, pin, gate, sink, reader or FakeReader(), worder or FakeWorder(),  # type: ignore[arg-type]
                    synth or FakeSynth(), trace)
        h.runner = TurnRunner(
            session=session, pin=pin, gate=gate, reader=h.reader, worder=h.worder, synth=h.synth,
            emergency_audio=emergency_audio or EmergencyAudio({}), filing_guard=FilingGuard.from_data(),
            grounding_guard=GroundingGuard.from_research(), trace=trace, clock=sink.clock, **runner_options,
        )
        return h

    return build


async def fill(session: GrievanceSession, until: str = "confirm", limit: int = 20) -> Snapshot:
    """Drive the session itself (setup only, not the behaviour under test) until the next goal is `until`."""
    if session.consent != "granted":
        session.grant_consent("screen")
    snap = session.snapshot()
    for _ in range(limit):
        if snap.next_goal.kind == until or (until == "llm" and snap.next_goal.speech == "llm"):
            return snap
        f = snap.next_goal.field
        assert snap.next_goal.kind in ("ask_field", "disambiguate"), snap.next_goal
        snap = await session.apply(TurnEvidence("", slot_readings={f: FILL.get(f, f"test {f}")}),
                                   expected_revision=snap.revision)
    raise AssertionError(f"never reached {until}: {snap.next_goal}")


async def seal(session: GrievanceSession) -> Snapshot:
    snap = await fill(session)
    session.confirm(snap.revision, "screen")
    return session.confirm(snap.revision, "spoken")


def seal_word(session: GrievanceSession) -> str:
    return session.locale_cfg["seal_phrases"][0]


@pytest.fixture
def no_network(monkeypatch):
    """Any connection or name lookup beyond loopback fails the check. Loopback stays open because the Windows
    event loop's self-pipe is a loopback socket pair."""
    loopback = {"127.0.0.1", "::1", "localhost"}
    connect, connect_ex, lookup = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def host_of(address) -> str:
        return str(address[0] if isinstance(address, tuple) else address)

    def guard(real):
        def wrapped(self, address, *a, **k):
            if host_of(address) not in loopback:
                raise AssertionError(f"network access during an emergency turn: {host_of(address)}")
            return real(self, address, *a, **k)

        return wrapped

    def guarded_lookup(host, *a, **k):
        if str(host) not in loopback:
            raise AssertionError(f"name lookup during an emergency turn: {host}")
        return lookup(host, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", guard(connect))
    monkeypatch.setattr(socket.socket, "connect_ex", guard(connect_ex))
    monkeypatch.setattr(socket, "getaddrinfo", guarded_lookup)


def write_clips(directory: Path, guidance_ids: list[str], languages=("ta", "en")) -> dict[tuple[str, str], bytes]:
    clips = {}
    for lang in languages:
        (directory / lang).mkdir(parents=True, exist_ok=True)
        for gid in guidance_ids:
            data = f"CLIP:{lang}:{gid}".encode()
            (directory / lang / (gid.replace("/", "__") + ".pcm")).write_bytes(data)
            clips[(gid, lang)] = data
    return clips
