"""Fake STT, LLM, and TTS providers with controllable timing and no network, plus a recording audio sink.

Each fake records what it was asked and when, so a check can assert on order, cancellation, and stage timing.
Delays are real asyncio sleeps in seconds; deadlines come from the pinned release, never from literals here.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from voice_runtime.voice.turn.contract import TurnContract
from voice_runtime.voice.turn.providers import AudioChunk, CallerTurn, LLMReading
from voice_runtime.workflow.civic.session import Snapshot

Clock = Callable[[], float]


class ProviderCalled(AssertionError):
    """A provider that must not run on this turn was called."""


class FakeSTT:
    """Turns a caller line into a committed turn whose last word was `final_delay_s` before it was finalized."""

    def __init__(self, final_delay_s: float = 0.12, clock: Clock = time.perf_counter) -> None:
        self.final_delay_s = final_delay_s
        self.clock = clock

    async def commit(self, text: str, confidence: float = 0.9) -> CallerTurn:
        last_word = self.clock()
        await asyncio.sleep(self.final_delay_s)
        return CallerTurn(text, confidence, last_word_at=last_word, final_at=self.clock())


@dataclass
class FakeReader:
    """The LLM reading. `script` maps call index -> slots (or a callable of the text). Runs `delay_s` per call."""

    script: Sequence[Mapping[str, Any] | Callable[[str], Mapping[str, Any]]] = ()
    delay_s: float = 0.0
    clock: Clock = time.perf_counter
    calls: list[tuple[str, int, float]] = field(default_factory=list)
    cancelled: int = 0
    before_return: Callable[[int], None] | None = None  # runs with no await as the i-th reading is handed over

    async def read(self, text: str, snapshot: Snapshot, turn_id: str) -> LLMReading:
        i = len(self.calls)
        self.calls.append((text, snapshot.revision, self.clock()))
        try:
            await asyncio.sleep(self.delay_s)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        entry = self.script[i] if i < len(self.script) else {}
        slots = entry(text) if callable(entry) else entry
        if self.before_return:
            self.before_return(i)
        return LLMReading(snapshot.revision, turn_id, dict(slots))


@dataclass
class FakeWorder:
    """The LLM wording a reply. `replies[i]` is a list of (delay_s, text) pieces for the i-th call."""

    replies: Sequence[Sequence[tuple[float, str]]] = ()
    clock: Clock = time.perf_counter
    contracts: list[TurnContract] = field(default_factory=list)
    yielded: list[tuple[int, str, float]] = field(default_factory=list)
    cancelled: int = 0
    before_yield: Callable[[str], None] | None = None  # runs with no await before the piece is handed over

    async def stream(self, contract: TurnContract) -> AsyncIterator[str]:
        i = len(self.contracts)
        self.contracts.append(contract)
        pieces = self.replies[i] if i < len(self.replies) else [(0.0, "ok.")]
        try:
            for delay, text in pieces:
                await asyncio.sleep(delay)
                if self.before_yield:
                    self.before_yield(text)
                self.yielded.append((i, text, self.clock()))
                yield text
        except (asyncio.CancelledError, GeneratorExit):
            self.cancelled += 1
            raise


@dataclass
class FakeSynth:
    """Streaming TTS: `chunks` audio chunks per text, the first after `first_delay_s`, the rest `chunk_delay_s` apart."""

    first_delay_s: float = 0.0
    chunk_delay_s: float = 0.0
    chunks: int = 2
    clock: Clock = time.perf_counter
    texts: list[tuple[str, float]] = field(default_factory=list)
    cancelled: int = 0

    async def stream(self, text: str, language: str) -> AsyncIterator[bytes]:
        self.texts.append((text, self.clock()))
        try:
            await asyncio.sleep(self.first_delay_s)
            for n in range(self.chunks):
                if n:
                    await asyncio.sleep(self.chunk_delay_s)
                yield f"{text}#{n}".encode()
        except (asyncio.CancelledError, GeneratorExit):
            self.cancelled += 1
            raise


class Exploding:
    """A reader, worder, or synth that fails the check if anything calls it."""

    def __init__(self, name: str) -> None:
        self.name = name

    async def read(self, *a: Any, **k: Any) -> LLMReading:
        raise ProviderCalled(f"{self.name}.read was called")

    def stream(self, *a: Any, **k: Any) -> AsyncIterator[Any]:
        raise ProviderCalled(f"{self.name}.stream was called")


@dataclass
class RecordingSink:
    clock: Clock = time.perf_counter
    played: list[tuple[AudioChunk, float]] = field(default_factory=list)
    clears: list[float] = field(default_factory=list)

    def play(self, chunk: AudioChunk) -> None:
        self.played.append((chunk, self.clock()))

    def clear(self) -> None:
        self.clears.append(self.clock())

    def texts(self, after: float = float("-inf")) -> list[str]:
        return [c.text for c, t in self.played if t >= after]

    def first(self, pred: Callable[[AudioChunk], bool]) -> tuple[AudioChunk, float] | None:
        return next(((c, t) for c, t in self.played if pred(c)), None)


async def wait_for(pred: Callable[[], bool], timeout_s: float = 1.5, what: str = "condition") -> None:
    """Poll a condition on the running loop; fail with `what` if it never holds."""
    end = time.perf_counter() + timeout_s
    while not pred():
        if time.perf_counter() > end:
            raise AssertionError(f"timed out waiting for {what}")
        await asyncio.sleep(0.005)
