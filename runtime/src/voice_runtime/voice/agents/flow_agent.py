"""The LiveKit side of a flow-driven call (D037, D050): a thin `Agent` that hands committed turns, screen actions,
and hang-up to the `TurnRunner`, plus the provider adapters the runner speaks through.

- `FlowAgent` never asks an LLM to reply on its own: each committed user turn goes to the runner and the SDK's
  own reply is stopped. LiveKit still owns VAD, STT, endpointing, and barge-in of the audio it is playing.
- `SessionSink` plays each playback generation as one `session.say(..., audio=...)` stream and interrupts it when
  the gate clears, so the gate stays the only owner of what the caller hears.
- `LLMReader`, `LLMWorder`, and `TTSSynth` wrap the LLM reading, the hosted LLM, and the TTS plugin.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Callable, Mapping
from typing import Any

from livekit import rtc
from livekit.agents import Agent, AgentSession, StopResponse, llm

from voice_runtime.voice.agents import civic_understand as cu
from voice_runtime.voice.turn.contract import TurnContract
from voice_runtime.voice.turn.playback import PlaybackGate
from voice_runtime.voice.turn.providers import AudioChunk, CallerTurn, LLMReading
from voice_runtime.voice.turn.runner import TurnRunner
from voice_runtime.workflow.civic.session import Snapshot, prompts

log = logging.getLogger("flow-agent")
CLIP_RATE = 24000  # emergency clips and acknowledgements stored as raw 16-bit mono PCM at this rate


def _frame(pcm: Any) -> rtc.AudioFrame:
    if isinstance(pcm, rtc.AudioFrame):
        return pcm
    data = bytes(pcm)
    data += b"\x00" * (len(data) % 2)
    return rtc.AudioFrame(data, CLIP_RATE, 1, len(data) // 2)


class SessionSink:
    """Plays each generation as one interruptible `session.say` stream."""

    def __init__(self, session: AgentSession) -> None:
        self.session = session
        self.gate: PlaybackGate | None = None
        self._queues: dict[int, asyncio.Queue[rtc.AudioFrame | None]] = {}
        self._texts: dict[int, list[str]] = {}
        self.on_spoken: Callable[[str, bool], None] | None = None  # (what this generation said, interrupted)

    def _note(self, chunk: AudioChunk) -> None:
        said = self._texts.setdefault(chunk.generation, [])
        if chunk.text and (not said or said[-1] != chunk.text):
            said.append(chunk.text)

    def _report(self, generation: int, interrupted: bool) -> None:
        said = self._texts.pop(generation, None)
        if said and self.on_spoken is not None:
            self.on_spoken(" ".join(said), interrupted)

    def play(self, chunk: AudioChunk) -> None:
        self._note(chunk)
        q = self._queues.get(chunk.generation)
        if q is None:
            q = self._queues[chunk.generation] = asyncio.Queue()
            handle = self.session.say(chunk.text, audio=self._frames(q), add_to_chat_ctx=False)
            gate, gen = self.gate, chunk.generation
            if gate is not None:
                handle.add_done_callback(lambda _h: gate.complete(gen))
        q.put_nowait(_frame(chunk.pcm))

    def end(self, generation: int) -> None:
        q = self._queues.pop(generation, None)
        if q is not None:
            q.put_nowait(None)
        self._report(generation, False)

    def clear(self) -> None:
        for gen in list(self._texts):
            self._report(gen, True)
        for q in self._queues.values():
            q.put_nowait(None)
        self._queues.clear()
        self.session.interrupt()

    @staticmethod
    async def _frames(q: asyncio.Queue[rtc.AudioFrame | None]) -> AsyncIterator[rtc.AudioFrame]:
        while (frame := await q.get()) is not None:
            yield frame


SPEAKABLE = re.compile(r"[A-Za-z஀-௿]")


class TTSSynth:
    def __init__(self, tts: Any) -> None:
        self.tts = tts

    async def stream(self, text: str, language: str) -> AsyncIterator[Any]:
        if not SPEAKABLE.search(text):  # Sarvam refuses text with no Tamil or Latin letter (a 400 that fails the turn)
            return
        async with self.tts.synthesize(text) as audio:
            async for ev in audio:
                yield ev.frame


class LLMReader:
    """The LLM reading (`civic_understand`), as slot readings bound to the revision it read."""

    def __init__(self, understanding: Mapping[str, Any]) -> None:
        self.cfg = {"understanding": dict(understanding)}

    async def read(self, text: str, snapshot: Snapshot, turn_id: str) -> LLMReading:
        reading = await cu.read(text, self.cfg) if cu.enabled(self.cfg) else None
        slots: dict[str, Any] = {}
        if reading:
            if reading.get("category"):
                slots["issue"] = cu.CATEGORY_WORDS.get(reading["category"], reading["category"])
            if reading.get("place"):
                slots["location"] = reading["place"]
        return LLMReading(snapshot.revision, turn_id, slots)


_LANG = {"ta": "Tamil in Tamil script", "en": "English", "tanglish": "Tanglish: Tamil in Latin letters mixed with English"}


def contract_prompt(c: TurnContract) -> str:
    """The short, cacheable instruction for one routine reply under the contract."""
    facts = "; ".join(f"{f.key}: {f.labels.get('en') or f.value}" for f in c.facts) or "none"
    field = prompts()["labels"]["fields"].get(c.goal.field or "", {}).get("en", c.goal.field or "")
    avoid = " | ".join(c.avoid[-3:]) or "none"
    return (
        "You word one short spoken reply for a civic grievance drafting service. The flow has already decided "
        f"what this turn does: {c.goal.kind} {field}.\n"
        f"Reply in {_LANG.get(c.language, c.language)}, at most {c.length_cap_chars} characters, one or two sentences.\n"
        f"You may mention only these facts: {facts}. Name no other place, number, office, or department.\n"
        "Never say or imply that a complaint was filed, submitted, registered, or sent anywhere, and never promise "
        "an outcome. Do not repeat these earlier replies: " + avoid + "\n"
        f"If unsure, say this instead: {c.fallback_text}"
    )


class LLMWorder:
    def __init__(self, model: llm.LLM) -> None:
        self.model = model

    async def stream(self, contract: TurnContract) -> AsyncIterator[str]:
        ctx = llm.ChatContext.empty()
        ctx.add_message(role="system", content=contract_prompt(contract))
        ctx.add_message(role="user", content="Say the reply now.")
        async with self.model.chat(chat_ctx=ctx) as stream:
            async for chunk in stream:
                delta = chunk.delta.content if chunk.delta else None
                if delta:
                    yield delta


_CARD_NAMES = {"route.department": {"ta": "துறை", "en": "department"}}


def card(snap: Snapshot, ended: bool = False) -> dict[str, Any]:
    """What the caller's page shows, all from the Layer 3 snapshot."""
    lang = snap.language
    if snap.next_goal.kind == "emergency_hold":
        stage = "emergency"
    elif snap.consent != "granted":
        stage = "ended" if ended or snap.consent == "refused" else "consent"
    elif snap.confirmation.sealed:
        stage = "sealed"
    else:
        stage = "confirm" if snap.next_goal.kind == "confirm" else "collecting"
    names = {**_CARD_NAMES, **prompts().get("labels", {}).get("fields", {})}

    def named(key: str) -> dict[str, str]:  # the caller page shows each row's name in Tamil and English
        n = names.get(key, {})
        return {"key": key, "label_ta": n.get("ta", key), "label_en": n.get("en", key)}

    facts = [{**named(f.key), "label": (v := f.labels.get(lang) or f.labels.get("en") or str(f.value)), "value": v}
             for f in snap.speakable_facts if f.grounding]
    missing = [named(k) for k, f in snap.fields.items() if f.status == "missing"]
    hazard = ({"priority": snap.emergency.priority, "rule_code": snap.emergency.rule_code,
               "emergency_number": snap.emergency.number} if snap.emergency.triggered else None)
    return {"stage": stage, "facts": facts, "missing": missing, "revision": snap.revision,
            "confirmations": {"spoken": snap.confirmation.spoken, "screen": snap.confirmation.screen},
            "can_confirm": stage == "confirm" and snap.confirmation.screen == 0, "draft_id": snap.draft_id,
            "hazard": hazard, "ended": ended}


class FlowAgent(Agent):
    def __init__(self, runner: TurnRunner, publish_card: Callable[[dict[str, Any]], None] | None = None) -> None:
        super().__init__(instructions="The turn runner decides every reply; this agent never replies on its own.")
        self.runner = runner
        self.publish_card = publish_card or (lambda c: None)
        self._tasks: set[asyncio.Task] = set()
        self._turn_task: asyncio.Task | None = None
        self._turn_text = ""

    def _spawn(self, coro: Any) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._done)
        return task

    def _done(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("turn failed call_id=%s: %s", self.runner.pin.call_id, type(task.exception()).__name__)
        self.publish_card(card(self.runner.session.snapshot()))

    async def on_enter(self) -> None:
        self._spawn(self.runner.start())

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage) -> None:
        conf = getattr(new_message, "transcript_confidence", None)
        text = (new_message.text_content or "").strip()
        # A caller who pauses mid-thought produces two finals. If the reply to the first has not finished,
        # supersede it and take both pieces as one turn, so "Anna Nagar ... streetlight" keeps the place.
        if self._turn_task is not None and not self._turn_task.done():
            self.runner.supersede()
            self._turn_task.cancel()
            text = f"{self._turn_text} {text}".strip()
        self._turn_text = text
        turn = CallerTurn(text, 0.9 if conf is None else max(conf, 0.0), final_at=time.monotonic())
        self._turn_task = self._spawn(self.runner.run_turn(turn))
        raise StopResponse()

    async def control(self, payload: str) -> str:
        """Screen actions over LiveKit RPC: consent, confirm, continue, typed text, or the card."""
        try:
            req = json.loads(payload or "{}")
        except ValueError:
            return json.dumps({"ok": False, "error": "bad json"})
        action = req.get("action")
        snap = self.runner.session.snapshot()
        if action in ("consent", "confirm", "continue"):
            out = await self.runner.screen_action(action, int(req.get("revision", snap.revision)))
            return json.dumps({"ok": out.source != "none", "goal": out.goal}, ensure_ascii=False)
        if action == "text":
            text = str(req.get("text") or "").strip()[:500]
            if text:
                self._spawn(self.runner.run_turn(CallerTurn(text, 1.0)))
            return json.dumps({"ok": True})
        if action == "card":
            return json.dumps(card(snap), ensure_ascii=False)
        return json.dumps({"ok": False, "error": f"unknown action {action}"})

    async def aclose(self) -> None:
        await self.runner.aclose()
