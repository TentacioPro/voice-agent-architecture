"""The turn runner: one call's flow-driven turns over the Layer 3 state API (D037). See the package docstring for
the step order and the exact Layer 3 calls.

The LiveKit adapter (`voice/agents/flow_agent.py`, Phase B) feeds committed STT turns, screen actions, and
barge-in into this object and routes the gate's sink to the session's audio output. The runner itself has no
LiveKit dependency, so the lab drives it with fake providers.

Phase A stub: every method is inert. Nothing is applied, spoken, sealed, or traced.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from voice_runtime.voice.definition import CallPin
from voice_runtime.voice.turn.contract import ReplySource
from voice_runtime.voice.turn.emergency import EmergencyAudio
from voice_runtime.voice.turn.guards import FilingGuard, GroundingGuard, GuardResult
from voice_runtime.voice.turn.playback import PlaybackGate
from voice_runtime.voice.turn.providers import CallerTurn, Reader, Synth, Worder
from voice_runtime.voice.turn.trace import TurnTrace
from voice_runtime.workflow.protocol import SessionProtocol


@dataclass(frozen=True)
class TurnOutcome:
    turn_id: str
    revision: int
    goal: str
    source: ReplySource
    text: str = ""
    generation: int | None = None
    fallback_used: bool = False
    guard: GuardResult | None = None
    sealed: bool = False


class TurnRunner:
    def __init__(
        self,
        *,
        session: SessionProtocol,
        pin: CallPin,
        gate: PlaybackGate,
        reader: Reader,
        worder: Worder,
        synth: Synth,
        emergency_audio: EmergencyAudio,
        filing_guard: FilingGuard,
        grounding_guard: GroundingGuard,
        trace: TurnTrace | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.session = session
        self.pin = pin
        self.gate = gate
        self.reader = reader
        self.worder = worder
        self.synth = synth
        self.emergency_audio = emergency_audio
        self.filing_guard = filing_guard
        self.grounding_guard = grounding_guard
        self.clock = clock
        self.trace = trace or TurnTrace(pin, clock)

    async def start(self) -> TurnOutcome:
        """The opening: the consent template, exact speech."""
        return TurnOutcome("", 0, "consent", "none")

    async def run_turn(self, turn: CallerTurn) -> TurnOutcome:
        """One committed caller turn through steps 1-7. A newer call supersedes this one."""
        return TurnOutcome("", 0, "", "none")

    async def screen_action(self, action: Literal["consent", "confirm"], revision: int) -> TurnOutcome:
        """A tap on the caller's page, tied to the revision the page showed."""
        return TurnOutcome("", revision, "", "none")

    def supersede(self) -> None:
        """Barge-in: cancel the current generation, the worder, the synth, and any pending reading."""

    async def aclose(self) -> None:
        """Hang-up: release providers and ignore late callbacks."""
