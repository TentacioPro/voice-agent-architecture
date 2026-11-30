"""Per-turn trace events. Every event carries the call ID, turn ID, context revision, runtime release, and agent
version from the call's pin, plus a timestamp from the runner clock, so a miss can be found and attributed by stage.

Stage names, in turn order: last_word, asr_final, safety, emergency_audio, understood, reading, applied, seal,
contract, llm_first_phrase, guard, ack, tts_first_audio, first_audio_out, fallback, superseded, turn_summary.
Call-level events (call_pinned, call_summary) use the turn ID `<call_id>#call`.
Sinks (the console trace and the Studio recorder) get each event as it happens; a failing sink never stops a turn.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from voice_runtime.voice.definition import CallPin

log = logging.getLogger("voice-turn")


@dataclass(frozen=True)
class TraceEvent:
    name: str
    call_id: str
    turn_id: str
    revision: int
    release: str
    agent_version: str
    at: float
    details: Mapping[str, Any] = field(default_factory=dict)


class TurnTrace:
    def __init__(self, pin: CallPin, clock: Callable[[], float], sinks: tuple[Callable[[TraceEvent], None], ...] = ()) -> None:
        self.pin = pin
        self.clock = clock
        self.sinks = sinks
        self.events: list[TraceEvent] = []

    def emit(self, name: str, turn_id: str, revision: int, *, at: float | None = None, **details: Any) -> None:
        """`at` backdates an event to a provider's own timestamp (STT's last word); default is the clock now.
        `turn_id` is Layer 2's turn ID; Layer 3's `snapshot.turn_id` rides in `details["l3_turn"]`."""
        event = TraceEvent(name, self.pin.call_id, turn_id, revision, self.pin.release.id, self.pin.definition.version,
                           self.clock() if at is None else at, details)
        self.events.append(event)
        for sink in self.sinks:
            try:
                sink(event)
            except Exception as exc:  # a trace sink never breaks a call
                log.debug("trace sink failed: %s", type(exc).__name__)
