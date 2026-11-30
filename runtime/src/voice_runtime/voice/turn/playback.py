"""The single playback gate (Layer 2 runtime invariant 2).

Each reply opens a generation bound to (turn ID, context revision). Only the current generation's chunks reach
the sink. Superseding or cancelling a generation clears the sink, and its late chunks and completion are dropped.
An emergency generation preempts any other.

Phase A stub: no generation filtering, like today's path.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from voice_runtime.voice.turn.providers import AudioChunk, AudioSink

Priority = Literal["normal", "emergency"]


@dataclass(frozen=True)
class Generation:
    id: int
    turn_id: str
    revision: int
    priority: Priority = "normal"


class PlaybackGate:
    def __init__(self, sink: AudioSink) -> None:
        self.sink = sink
        self._next = 0
        self.current: Generation | None = None

    def open(self, turn_id: str, revision: int, priority: Priority = "normal") -> Generation:
        self._next += 1
        self.current = Generation(self._next, turn_id, revision, priority)
        return self.current

    def write(self, chunk: AudioChunk) -> bool:
        self.sink.play(chunk)
        return True

    def cancel(self, generation: int | None = None) -> None:
        """Barge-in or a newer turn: invalidate, then clear the sink before waiting on providers."""

    def complete(self, generation: int) -> None:
        """A playout finished. A stale completion never releases the current generation."""

    def is_current(self, generation: int) -> bool:
        return True
