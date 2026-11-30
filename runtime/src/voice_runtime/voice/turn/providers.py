"""Provider seams for one turn. LiveKit plugins (Sarvam, Deepgram, OpenAI, Cartesia) sit behind these in the
worker; the lab's fake providers implement them with controllable timing and no network."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from voice_runtime.voice.turn.contract import TurnContract
from voice_runtime.workflow.civic.session import Snapshot


@dataclass(frozen=True)
class CallerTurn:
    """A committed caller turn from STT. Times are the runner clock's seconds."""

    text: str
    confidence: float = 0.9
    last_word_at: float | None = None
    final_at: float | None = None


@dataclass(frozen=True)
class LLMReading:
    """Slot readings from the LLM, bound to the revision and turn they were read against."""

    revision: int
    turn_id: str
    slots: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AudioChunk:
    turn_id: str
    generation: int
    revision: int
    text: str
    pcm: bytes = b""
    source: str = "tts"  # tts | template | emergency_audio | fallback


class Reader(Protocol):
    async def read(self, text: str, snapshot: Snapshot, turn_id: str) -> LLMReading: ...


class Worder(Protocol):
    def stream(self, contract: TurnContract) -> AsyncIterator[str]: ...


class Synth(Protocol):
    def stream(self, text: str, language: str) -> AsyncIterator[bytes]: ...


class AudioSink(Protocol):
    def play(self, chunk: AudioChunk) -> None: ...

    def clear(self) -> None: ...
