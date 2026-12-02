"""The turn runner: one call's flow-driven turns over the Layer 3 state API (D037, D050). See the package docstring
for the step order and the exact Layer 3 calls.

The LiveKit adapter (`voice/agents/flow_agent.py`) feeds committed STT turns, screen actions, and barge-in into
this object and routes the gate's sink to the session's audio output. The runner itself has no LiveKit
dependency, so the lab drives it with fake providers.

Each turn runs in its own task. A newer turn, a barge-in, or a hang-up bumps the epoch and cancels that task; the
turn checks the epoch after every provider await, and the playback gate drops any chunk from an old generation,
so a result already in flight when the turn was superseded stays silent.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from collections.abc import AsyncIterator, Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Literal

from voice_runtime.voice.definition import CallPin
from voice_runtime.voice.turn.acknowledgements import Acknowledgements
from voice_runtime.voice.turn.contract import ReplySource, TurnContract, build_contract
from voice_runtime.voice.turn.emergency import EmergencyAudio
from voice_runtime.voice.turn.guards import FilingGuard, GroundingGuard, GuardResult
from voice_runtime.voice.turn.language import detect_language, markers_version
from voice_runtime.voice.turn.playback import Generation, PlaybackGate
from voice_runtime.voice.turn.providers import AudioChunk, CallerTurn, LLMReading, Reader, Synth, Worder
from voice_runtime.voice.turn.trace import TurnTrace
from voice_runtime.workflow.civic.research import find_phrase, tokens
from voice_runtime.workflow.civic.session import NotReady, Snapshot, StaleRevision, TurnEvidence
from voice_runtime.workflow.protocol import SessionProtocol

ReadingPolicy = Literal["when_unfilled", "always"]
_CLAUSE = re.compile(r"(?<=[.!?।])\s+")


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
    field: str | None = None
    language: str = ""


@dataclass
class _Speculation:
    """An LLM reading started on the caller's pause, for one text and one revision (D051)."""

    text: str
    revision: int
    task: asyncio.Task


class _Superseded(Exception):
    """The turn was superseded while a provider was working; nothing more of it may play or be applied."""


def _turn_number(turn_id: str) -> int:
    tail = turn_id.rsplit("#", 1)[-1] if turn_id else ""
    return int(tail) if tail.isdigit() else 0


def _norm(text: str) -> str:
    return " ".join(tokens(text))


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
        acknowledgements: Acknowledgements | None = None,
        reading: ReadingPolicy = "when_unfilled",
    ) -> None:
        self.session: Any = session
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
        self.acknowledgements = acknowledgements or Acknowledgements.from_data()
        self.reading = reading
        self._epoch = 0
        self._work: asyncio.Task | None = None
        self._closed = False
        self._local = _turn_number(session.turn_id)  # a resumed call keeps counting
        self._count = 0
        self._history: dict[tuple[str, str | None], list[str]] = {}
        self._ack_audio: dict[str, list[Any]] = {}
        self._ack_next = 0
        self._started: set[int] = set()
        self._routine = self._fallbacks = self._blocks = 0
        self._completed = False
        self._spec: _Speculation | None = None
        self._spec_count = 0
        self._call_id = f"{pin.call_id}#call"
        self.trace.emit("call_pinned", self._call_id, 0, level=pin.definition.level, language=pin.definition.language,
                        filing_claims=filing_guard.version, acknowledgements=self.acknowledgements.version,
                        language_markers=markers_version(session.locale_cfg), turn_detection=pin.definition.turn_detection,
                        tts=dict(pin.definition.tts))

    # ---- public ----

    async def start(self) -> TurnOutcome:
        """The opening: the consent template, exact speech. Prepares the acknowledgement audio first."""
        await self._prepare_acks()
        tid = self._turn_id()
        return await self._own(lambda epoch: self._template_reply(tid, self.session.snapshot(), epoch, None), tid)

    async def run_turn(self, turn: CallerTurn) -> TurnOutcome:
        """One committed caller turn through steps 1-7. A newer call supersedes this one."""
        tid = self._turn_id()
        return await self._own(lambda epoch: self._turn(turn, tid, epoch), tid)

    async def screen_action(self, action: Literal["consent", "confirm", "continue"], revision: int) -> TurnOutcome:
        """A tap on the caller's page, tied to the revision the page showed. Consent and confirmation are Layer 3's."""
        tid = self._turn_id()
        return await self._own(lambda epoch: self._screen(action, revision, tid, epoch), tid)

    def on_pause(self, text: str) -> None:
        """The caller paused with stable STT text: start the LLM reading speculatively (D051). It never writes state
        or speaks; the committed turn reuses it only for the same text and revision."""
        snap = self.session.snapshot()
        if self._closed or snap.consent != "granted" or not text.strip():
            return
        goal = snap.next_goal
        if goal.speech != "llm" or not self._needs_reading(goal, text):
            return
        spec = self._spec
        if spec is not None and spec.text == _norm(text) and spec.revision == snap.revision:
            return  # the same pause reported twice
        self._drop_speculation("speculation_discarded", "replaced")
        self._spec_count += 1
        tid = f"{self.pin.call_id}#spec{self._spec_count}"
        self._spec = _Speculation(_norm(text), snap.revision, asyncio.ensure_future(self.reader.read(text, snap, tid)))
        self.trace.emit("speculation_started", tid, snap.revision)

    def on_resume(self) -> None:
        """The caller resumed before the turn committed: cancel the speculative reading."""
        self._drop_speculation("speculation_cancelled", "resumed")

    def _drop_speculation(self, event: str, reason: str) -> None:
        spec, self._spec = self._spec, None
        if spec is not None:
            spec.task.cancel()
            self.trace.emit(event, f"{self.pin.call_id}#spec{self._spec_count}", spec.revision, reason=reason)

    async def _speculated(self, text: str, snap: Snapshot, tid: str) -> LLMReading | None:
        """The speculative reading, if it read this text at this revision; otherwise drop it and return None."""
        spec = self._spec
        if spec is None:
            return None
        if spec.text != _norm(text) or spec.revision != snap.revision:
            self._drop_speculation("speculation_discarded", "text" if spec.text != _norm(text) else "revision")
            return None
        self._spec = None
        try:
            reading = await spec.task
        except asyncio.CancelledError:
            if self._epoch_cancelled():
                raise
            self.trace.emit("speculation_discarded", tid, snap.revision, reason="cancelled")
            return None
        except Exception as exc:  # a failed speculation falls back to reading at commit
            self.trace.emit("speculation_discarded", tid, snap.revision, reason=type(exc).__name__)
            return None
        self.trace.emit("speculation_used", tid, snap.revision)
        return LLMReading(spec.revision, tid, reading.slots)

    def _epoch_cancelled(self) -> bool:
        task = asyncio.current_task()
        return task is not None and task.cancelling() > 0

    def supersede(self) -> None:
        """Barge-in: cancel the current generation, the worder, the synth, and any pending reading."""
        self._epoch += 1
        if self._work is not None and not self._work.done():
            self._work.cancel()
        if self.gate.current is not None:
            self.gate.cancel()

    async def aclose(self) -> None:
        """Hang-up: release providers, ignore late callbacks, and record the call's quality rates once."""
        if self._closed:
            return
        self._closed = True
        self._drop_speculation("speculation_cancelled", "hang-up")
        work = self._work
        self.supersede()
        if work is not None:
            with contextlib.suppress(BaseException):
                await work
        routine = self._routine
        self.trace.emit("call_summary", self._call_id, self.session.snapshot().revision, routine_turns=routine,
                        turns=self._count, fallbacks=self._fallbacks, blocks=self._blocks,
                        fallback_rate=self._fallbacks / routine if routine else 0.0,
                        block_rate=self._blocks / routine if routine else 0.0)

    # ---- turn ownership ----

    def _turn_id(self) -> str:
        """Layer 2 issues every turn's ID; Layer 3 records it on the turns and consent answers it applies (D050)."""
        self._local += 1
        return f"{self.pin.call_id}#{self._local}"

    async def _own(self, body: Callable[[int], Coroutine[Any, Any, TurnOutcome]], tid: str) -> TurnOutcome:
        if self._closed:
            return TurnOutcome(tid, self.session.snapshot().revision, "", "none")
        self.supersede()
        epoch = self._epoch
        self._count += 1
        work = asyncio.ensure_future(body(epoch))
        self._work = work
        try:
            return await work
        except (asyncio.CancelledError, _Superseded):
            self.trace.emit("superseded", tid, self.session.snapshot().revision)
            return TurnOutcome(tid, self.session.snapshot().revision, "", "none")
        finally:
            if self._work is work:
                self._work = None

    def _live(self, epoch: int, gen: Generation | None = None) -> None:
        if epoch != self._epoch or self._closed or (gen is not None and not self.gate.is_current(gen.id)):
            raise _Superseded

    # ---- one caller turn ----

    async def _turn(self, turn: CallerTurn, tid: str, epoch: int) -> TurnOutcome:
        s = self.session
        start = self.clock()
        basis = turn.last_word_at if turn.last_word_at is not None else start
        snap = s.snapshot()
        if turn.last_word_at is not None:
            self.trace.emit("last_word", tid, snap.revision, at=turn.last_word_at)
        if turn.final_at is not None:
            self.trace.emit("asr_final", tid, snap.revision, at=turn.final_at)
        mix = detect_language(turn.text, s.locale_cfg, "ta" if s.language == "ta" else "en")

        # 1. safety, in code
        consented = snap.consent == "granted"
        verdict = None
        if not consented:
            snap = s.answer_consent(turn.text, turn_id=tid)
            triggered = snap.emergency.triggered and snap.emergency.new_this_turn
        else:
            verdict = await s.evaluate_emergency(turn.text)
            self._live(epoch)
            snap = s.snapshot()
            triggered = verdict.triggered
        self.trace.emit("safety", tid, snap.revision, triggered=triggered, rule=snap.emergency.rule_code)
        if snap.next_goal.kind == "emergency_hold":
            self._drop_speculation("speculation_discarded", "emergency")  # no LLM call stays open during guidance
            return self._emergency(tid, snap)

        # 2. understanding: the deterministic reader decides whether the LLM reading is needed; one apply per turn
        if consented and snap.consent == "granted":
            goal_before = snap.next_goal
            slots: dict[str, Any] = {}
            read_at = snap.revision
            self.trace.emit("understood", tid, snap.revision, settled=not self._needs_reading(goal_before, turn.text))
            if self._needs_reading(goal_before, turn.text):
                reading = await self._speculated(turn.text, snap, tid) or await self.reader.read(turn.text, snap, tid)
                self._live(epoch)
                slots, read_at = dict(reading.slots), reading.revision
                self.trace.emit("reading", tid, snap.revision, slots=sorted(slots))
            else:
                self._drop_speculation("speculation_discarded", "settled")
            try:
                snap = await s.apply(TurnEvidence(turn.text, turn.confidence, slots, turn_id=tid),
                                     expected_revision=read_at, emergency=verdict)
            except StaleRevision:  # the draft moved while the LLM read: drop the reading, keep the caller's words
                self.trace.emit("reading_stale", tid, s.revision, read_at=read_at)
                snap = await s.apply(TurnEvidence(turn.text, turn.confidence, turn_id=tid),
                                     expected_revision=s.revision, emergency=verdict)
            self._live(epoch)
            self.trace.emit("applied", tid, snap.revision, l3_turn=snap.turn_id)

            # 6. the seal, in code: a spoken confirmation of the revision read this turn
            if goal_before.kind == "confirm" and snap.next_goal.kind == "confirm" and s.is_confirmation(turn.text):
                try:
                    snap = s.confirm(snap.revision, "spoken")
                except (StaleRevision, NotReady):
                    snap = s.snapshot()
                self.trace.emit("seal", tid, snap.revision, sealed=snap.confirmation.sealed,
                                spoken=snap.confirmation.spoken, screen=snap.confirmation.screen)
        return await self._reply(tid, snap, epoch, basis, mix)

    def _needs_reading(self, goal: Any, text: str) -> bool:
        """The LLM reading runs only when the deterministic reader leaves the goal unfilled (D050), or on a
        read-back or closing turn that carries a correction word, since a reopen needs the new value read."""
        s = self.session
        if goal.kind in ("confirm", "closing"):
            words = tokens(text)
            markers = [*s.locale_cfg.get("correction_verbs", []), *s.locale_cfg.get("reopen_negations", [])]
            return any(find_phrase(tokens(m), words) is not None for m in markers)
        if goal.speech != "llm":
            return False
        if self.reading == "always":
            return True
        r = s.plugin.read(text) if text.strip() else None
        if r is None:
            return True
        if goal.field == "issue":
            return not r.intent
        if goal.field == "location":
            return r.place is None
        return True

    # ---- replies ----

    async def _reply(self, tid: str, snap: Snapshot, epoch: int, basis: float, mix: str) -> TurnOutcome:
        s = self.session
        goal = snap.next_goal
        key = (goal.kind, goal.field)
        fallback = s.fallback_prompt(goal)
        contract = build_contract(snap, self.pin.definition, fallback, turn_id=tid, language=mix,
                                  avoid=tuple(self._history.get(key, ())))
        self.trace.emit("contract", tid, snap.revision, goal=goal.kind, field=goal.field, source=contract.source,
                        language=mix, l3_turn=snap.turn_id)
        if contract.source != "llm":
            return await self._template_reply(tid, snap, epoch, basis, contract=contract, mix=mix)
        self._routine += 1
        gen = self.gate.open(tid, snap.revision)
        ack = asyncio.ensure_future(self._ack_after(gen, basis, epoch))
        try:
            text, guard, reason = await self._word(contract, gen, epoch, basis)
            fell_back = reason is not None
            if fell_back:
                self._fallbacks += 1
                self._blocks += guard is not None and not guard.ok
                text = self._vary(key, fallback)
                self.trace.emit("fallback", tid, snap.revision, reason=reason)
                await self._say(gen, text, "fallback", epoch, basis)
            self._history.setdefault(key, []).append(text)
            self.gate.finish(gen.id)
        finally:
            ack.cancel()
        self._summary(tid, snap, "template" if fell_back else "llm", fell_back, guard)
        return TurnOutcome(tid, snap.revision, goal.kind, "template" if fell_back else "llm", text, gen.id, fell_back,
                           guard, snap.confirmation.sealed, goal.field, mix)

    async def _template_reply(self, tid: str, snap: Snapshot, epoch: int, basis: float | None, *,
                              contract: TurnContract | None = None, mix: str = "") -> TurnOutcome:
        goal = snap.next_goal
        text = self.session.fallback_prompt(goal)
        gen = self.gate.open(tid, snap.revision)
        ack = asyncio.ensure_future(self._ack_after(gen, basis, epoch)) if basis is not None else None
        try:
            await self._say(gen, text, "template", epoch, basis)
            self.gate.finish(gen.id)
        finally:
            if ack:
                ack.cancel()
        self._summary(tid, snap, "template", False, None)
        return TurnOutcome(tid, snap.revision, goal.kind, "template", text, gen.id, False, None,
                           snap.confirmation.sealed, goal.field, mix or snap.language)

    def _emergency(self, tid: str, snap: Snapshot) -> TurnOutcome:
        """Prerecorded guidance at emergency priority: no reader, worder, synth, or network."""
        gen = self.gate.open(tid, snap.revision, "emergency")
        gid = snap.emergency.guidance_id
        pcm = self.emergency_audio.clip(gid, self.session.language)
        self.gate.write(AudioChunk(tid, gen.id, snap.revision, gid, pcm, "emergency_audio"))
        self.gate.finish(gen.id)
        self.trace.emit("emergency_audio", tid, snap.revision, guidance_id=gid, rule=snap.emergency.rule_code)
        self._summary(tid, snap, "emergency_audio", False, None)
        return TurnOutcome(tid, snap.revision, snap.next_goal.kind, "emergency_audio", gid, gen.id,
                           language=self.session.language)

    async def _word(self, contract: TurnContract, gen: Generation, epoch: int,
                    basis: float) -> tuple[str, GuardResult | None, str | None]:
        """Stream the LLM under the contract. Returns the spoken text, the failing guard, and why it fell back."""
        deadline = self.pin.release.deadlines.llm_first_phrase_ms / 1000
        stream: AsyncIterator[str] = self.worder.stream(contract)
        spoken: list[str] = []
        avoid = {_norm(a) for a in contract.avoid}
        try:
            first = True
            while True:
                try:
                    nxt = stream.__anext__()
                    piece = await (asyncio.wait_for(nxt, deadline) if first else nxt)
                except StopAsyncIteration:
                    break
                except TimeoutError:
                    return "", None, "deadline"
                self._live(epoch, gen)
                if first:
                    self.trace.emit("llm_first_phrase", contract.turn_id, contract.revision)
                    first = False
                for clause in (c for c in _CLAUSE.split(piece) if c.strip()):
                    guard = self.filing_guard.check(clause, contract.language)
                    if guard.ok:
                        guard = self.grounding_guard.check(clause, contract.facts, contract.language)
                    if guard.ok and _norm(clause) in avoid:
                        guard = GuardResult(False, "repeat", clause)
                    self.trace.emit("guard", contract.turn_id, contract.revision, ok=guard.ok, reason=guard.reason,
                                    filing_claims=self.filing_guard.version)
                    if not guard.ok:
                        return " ".join(spoken), (guard if guard.reason != "repeat" else None), guard.reason
                    await self._say(gen, clause, "tts", epoch, basis)
                    spoken.append(clause)
            if not spoken:
                return "", None, "empty"
            return " ".join(spoken), None, None
        finally:
            with contextlib.suppress(BaseException):
                await stream.aclose()  # type: ignore[attr-defined]

    def _vary(self, key: tuple[str, str | None], text: str) -> str:
        """The fallback, prefixed with an acknowledgement when this goal already heard it, so no sentence repeats."""
        said = {_norm(t) for t in self._history.get(key, ())}
        options = [text] + [f"{a} {text}" for a in self.acknowledgements.texts.get(self.session.language, ())]
        return next((o for o in options if _norm(o) not in said), text)

    async def _say(self, gen: Generation, text: str, source: str, epoch: int, basis: float | None) -> None:
        tts_first = True
        async for pcm in self.synth.stream(text, self.session.language):
            self._live(epoch, gen)
            if tts_first:
                self.trace.emit("tts_first_audio", gen.turn_id, gen.revision, source=source)
                tts_first = False
            self._write(gen, text, pcm, source, basis)

    def _write(self, gen: Generation, text: str, pcm: Any, source: str, basis: float | None) -> None:
        if not self.gate.write(AudioChunk(gen.turn_id, gen.id, gen.revision, text, pcm, source)):
            raise _Superseded
        if source != "ack" and gen.id not in self._started:
            self._started.add(gen.id)
            now = self.clock()
            details: dict[str, Any] = {"source": source, "gate_ms": self.pin.release.deadlines.first_audio_gate_ms}
            if basis is not None:
                details["elapsed_ms"] = (now - basis) * 1000
            self.trace.emit("first_audio_out", gen.turn_id, gen.revision, at=now, **details)

    # ---- acknowledgements ----

    async def _prepare_acks(self) -> None:
        lang = self.session.language
        for text in self.acknowledgements.texts.get(lang, ()):
            if text not in self._ack_audio:
                self._ack_audio[text] = [pcm async for pcm in self.synth.stream(text, lang)]

    async def _ack_after(self, gen: Generation, basis: float | None, epoch: int) -> None:
        """If no substantive audio has started by `ack_by_ms` after the last word, play a prepared acknowledgement."""
        if basis is None or not self._ack_audio:
            return
        await asyncio.sleep(max(0.0, basis + self.pin.release.deadlines.ack_by_ms / 1000 - self.clock()))
        if epoch != self._epoch or gen.id in self._started or not self.gate.is_current(gen.id):
            return
        texts = list(self._ack_audio)
        text = texts[self._ack_next % len(texts)]
        self._ack_next += 1
        for pcm in self._ack_audio[text]:
            if not self.gate.write(AudioChunk(gen.turn_id, gen.id, gen.revision, text, pcm, "ack")):
                return
        self.trace.emit("ack", gen.turn_id, gen.revision, text_index=texts.index(text),
                        elapsed_ms=(self.clock() - basis) * 1000, acknowledgements=self.acknowledgements.version)

    # ---- screen actions ----

    async def _screen(self, action: str, revision: int, tid: str, epoch: int) -> TurnOutcome:
        s = self.session
        if action == "consent":
            s.grant_consent("screen", turn_id=tid)
        elif action == "confirm":
            try:
                s.confirm(revision, "screen")
            except (StaleRevision, NotReady) as exc:
                self.trace.emit("screen_confirm_refused", tid, s.revision, reason=type(exc).__name__, shown=revision)
        elif action == "continue":
            s.continue_after_emergency()
        snap = s.snapshot()
        self.trace.emit("screen", tid, snap.revision, action=action, sealed=snap.confirmation.sealed,
                        screen=snap.confirmation.screen)
        return await self._template_reply(tid, snap, epoch, None)

    # ---- metrics ----

    def _summary(self, tid: str, snap: Snapshot, reply: str, fallback: bool, guard: GuardResult | None) -> None:
        details: dict[str, Any] = {"reply": reply, "fallback": fallback, "guard_block": bool(guard and not guard.ok),
                                   "goal": snap.next_goal.kind}
        if snap.confirmation.sealed and not self._completed:
            self._completed = True
            details["turns_to_completion"] = self._count
        self.trace.emit("turn_summary", tid, snap.revision, **details)
