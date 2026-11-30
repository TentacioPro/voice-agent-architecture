"""Per-turn trace events. Every event carries the call ID, turn ID, context revision, runtime release, and agent
version from the call's pin, plus a timestamp from the runner clock, so a miss can be found and attributed by stage.

Stage names, in turn order: last_word, asr_final, safety, emergency_audio, reading, applied, contract,
llm_first_phrase, guard, tts_first_audio, first_audio_out, fallback, seal, superseded.
Phase A stub: events are not recorded.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from voice_runtime.voice.definition import CallPin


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
        return None
