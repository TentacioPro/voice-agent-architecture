"""Text-mode civic agent for Studio's text panel and the evals runner (Layer 4 callers), on the same `TurnRunner`
and Layer 3 session as a voice call.

Consent, confirmations, and the seal all come from Layer 3. The agent runs at the scripted level with no
providers, so every reply is the exact template for the goal; `tts_text` is that text. It keeps the old
`handle_text` / `screen_consent` / `screen_confirm` / `card` names so Layer 4 imports keep working until its
own cycle rewires them. `engine` is accepted and ignored: the ported orchestrator no longer serves calls.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from typing import Any

from voice_runtime.voice.agents.flow_agent import card
from voice_runtime.voice.definition import AgentDefinition, RuntimeRelease, pin_call
from voice_runtime.voice.turn.contract import TurnContract
from voice_runtime.voice.turn.emergency import EmergencyAudio
from voice_runtime.voice.turn.guards import FilingGuard, GroundingGuard
from voice_runtime.voice.turn.playback import PlaybackGate
from voice_runtime.voice.turn.providers import AudioChunk, CallerTurn, LLMReading
from voice_runtime.voice.turn.runner import TurnOutcome, TurnRunner
from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.session import GrievanceSession, Snapshot, goal


class _TextSynth:
    async def stream(self, text: str, language: str) -> AsyncIterator[bytes]:
        yield text.encode()


class _NoLLM:
    async def read(self, text: str, snapshot: Snapshot, turn_id: str) -> LLMReading:
        return LLMReading(snapshot.revision, turn_id)

    async def stream(self, contract: TurnContract) -> AsyncIterator[str]:
        return
        yield ""


class _Sink:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def play(self, chunk: AudioChunk) -> None:
        if not self.texts or self.texts[-1] != chunk.text:
            self.texts.append(chunk.text)

    def clear(self) -> None:
        return None


class _TemplateGuidance(EmergencyAudio):
    """In text mode the emergency guidance is the approved hold template itself."""

    def __init__(self, session: GrievanceSession) -> None:
        super().__init__({})
        self.session = session

    def clip(self, guidance_id: str, language: str) -> bytes:
        return self.session.fallback_prompt(goal("emergency_hold"), language).encode()


class CivicAgent:
    def __init__(self, *, call_id: str, config: dict[str, Any], engine: Any = None,
                 on_decision: Callable[[dict[str, Any]], None] | None = None) -> None:
        definition = replace(AgentDefinition.from_config("studio-text", "text", config), level="scripted",
                             turn_detection="vad")
        self.pin = pin_call(call_id, RuntimeRelease("text-panel"), lambda: definition)
        self.session = GrievanceSession(call_id, store=SQLiteDraftStore(":memory:"), agent_version="text",
                                        language=definition.language)
        self.sink = _Sink()
        none = _NoLLM()
        self.runner = TurnRunner(session=self.session, pin=self.pin, gate=PlaybackGate(self.sink), reader=none,
                                 worder=none, synth=_TextSynth(), emergency_audio=_TemplateGuidance(self.session),
                                 filing_guard=FilingGuard.from_data(), grounding_guard=GroundingGuard.from_research())
        self.on_decision = on_decision or (lambda d: None)
        self.ended = False

    def _decision(self, out: TurnOutcome, user_text: str, source: str = "voice") -> dict[str, Any]:
        snap = self.session.snapshot()
        self.ended = self.ended or snap.consent == "refused"
        d = {"kind": out.goal or "noop", "source": source, "user_text": user_text, "tts_text": out.text,
             "reply_source": out.source, "draft_revision": out.revision, "confirmation_count":
             snap.confirmation.spoken + snap.confirmation.screen, "case_status": "APPROVED" if out.sealed else None,
             "call_ended": self.ended, "safety_verdict": {"priority": snap.emergency.priority,
             "rule_code": snap.emergency.rule_code, "emergency_number": snap.emergency.number}}
        self.on_decision(d)
        return d

    async def handle_text(self, text: str, confidence: float | None = None) -> dict[str, Any]:
        if self.ended:
            return {"kind": "ignored_after_end", "tts_text": ""}
        out = await self.runner.run_turn(CallerTurn(text, 0.9 if confidence is None else max(confidence, 0.0)))
        return self._decision(out, text)

    async def screen_consent(self) -> dict[str, Any]:
        out = await self.runner.screen_action("consent", self.session.revision)
        return self._decision(out, "[screen: consent]", "screen")

    async def screen_confirm(self) -> dict[str, Any]:
        out = await self.runner.screen_action("confirm", self.session.revision)
        return self._decision(out, "[screen: confirm]", "screen")

    def card(self) -> dict[str, Any]:
        return card(self.session.snapshot(), self.ended)
