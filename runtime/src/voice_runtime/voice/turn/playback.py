"""The single playback gate (Layer 2 runtime invariant 2).

Each reply opens a generation bound to (turn ID, context revision). Only the current generation's chunks reach
the sink. Opening a new generation, or cancelling the current one, clears the sink first, so a superseded
reply's late chunks and its completion are dropped. An emergency generation preempts any other.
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
        if self.current is not None:
            self.cancel(self.current.id)
        self._next += 1
        self.current = Generation(self._next, turn_id, revision, priority)
        return self.current

    def write(self, chunk: AudioChunk) -> bool:
        if not self.is_current(chunk.generation):
            return False
        self.sink.play(chunk)
        return True

    def cancel(self, generation: int | None = None) -> None:
        """Barge-in or a newer turn: invalidate, then clear the sink before waiting on providers."""
        if self.current is not None and generation in (None, self.current.id):
            self.current = None
            self.sink.clear()

    def finish(self, generation: int) -> None:
        """The runner wrote the last chunk of this reply; a streaming sink may close its audio."""
        end = getattr(self.sink, "end", None)
        if end is not None and self.is_current(generation):
            end(generation)

    def complete(self, generation: int) -> None:
        """A playout finished. A stale completion never releases the current generation."""
        if self.current is not None and self.current.id == generation:
            self.current = None

    def is_current(self, generation: int) -> bool:
        return self.current is not None and self.current.id == generation
