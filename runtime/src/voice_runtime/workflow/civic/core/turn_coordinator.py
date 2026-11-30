"""Per-session turn state for the civic core: the epoch counter that drops stale results, the slot
context, and the stop-cue matcher. Audio-level turn-taking (endpointing, barge-in) is LiveKit's job.
"""

from __future__ import annotations

import re
from typing import Dict, Optional, Set

from voice_runtime.workflow.civic.core.contracts import SlotKind, TurnState

_PUNCT_RE = re.compile(r"[^\w\s\u0B80-\u0BFF]+", re.UNICODE)


def strip_punctuation(text: str) -> str:
    return _PUNCT_RE.sub("", text or "").strip().lower()


class TurnCoordinator:
    def __init__(self, locale_cfg: Dict) -> None:
        self.state: TurnState = TurnState.LISTENING
        self.epoch: int = 1
        self.active_slot_kind: SlotKind = SlotKind.FREE_TEXT
        self.in_critical_confirmation: bool = False

        ep = locale_cfg.get("endpointing_ms", {})
        self.endpointing_ms: Dict[SlotKind, int] = {
            SlotKind.YES_NO: int(ep.get("YES_NO", 200)),
            SlotKind.SHORT_CHOICE: int(ep.get("SHORT_CHOICE", 420)),
            SlotKind.FREE_TEXT: int(ep.get("FREE_TEXT", 700)),
            SlotKind.DIGITS: int(ep.get("DIGITS", 1000)),
            SlotKind.ADDRESS: int(ep.get("ADDRESS", 1050)),
        }
        self.max_low_conf_extension_ms: int = min(int(ep.get("max_low_conf_extension_ms", 1500)), 1500)

        self.backchannels: Set[str] = {strip_punctuation(x) for x in locale_cfg.get("backchannels", [])}
        self.stop_cues: Set[str] = {strip_punctuation(x) for x in locale_cfg.get("stop_cues", [])}
        self.listening_cues = list(locale_cfg.get("listening_cues", ["Mm-hmm."]))

        # Timing / cadence state
        self.pause_hold_window_ms: int = 300
        self.listening_cue_after_ms: int = 5500
        self.ema_pause_ms: float = 450.0
        self.ema_alpha: float = 0.25

        self._speech_start_ns: Optional[int] = None
        self._silence_start_ns: Optional[int] = None
        self._barge_hold_start_ns: Optional[int] = None
        self._playback_paused: bool = False
        self._last_listening_cue_ns: int = 0

    def set_slot_context(self, slot_kind: SlotKind, in_critical_confirmation: bool = False) -> None:
        self.active_slot_kind = slot_kind
        self.in_critical_confirmation = in_critical_confirmation

    def bump_epoch(self, reason: str = "cancel") -> int:
        self.epoch += 1
        self._playback_paused = False
        self._barge_hold_start_ns = None
        return self.epoch

    def is_epoch_current(self, epoch: int) -> bool:
        return epoch == self.epoch

    def enter_thinking(self) -> None:
        if self.state == TurnState.HUMAN_HANDOFF:
            return
        self.state = TurnState.THINKING

    def enter_speaking(self) -> None:
        if self.state == TurnState.HUMAN_HANDOFF:
            return
        self.state = TurnState.SPEAKING
        self._playback_paused = False
        self._barge_hold_start_ns = None

    def enter_tool_pending(self) -> None:
        if self.state == TurnState.HUMAN_HANDOFF:
            return
        self.state = TurnState.TOOL_PENDING

    def resume_from_handoff(self) -> int:
        if self.state != TurnState.HUMAN_HANDOFF:
            return self.epoch
        self.state = TurnState.LISTENING
        return self.bump_epoch("resume_from_handoff")

    def is_stop_cue(self, text: str) -> bool:
        cleaned = strip_punctuation(text)
        if not cleaned:
            return False
        if cleaned in self.stop_cues:
            return True
        return any(f" {cue} " in f" {cleaned} " for cue in self.stop_cues if len(cue) >= 4)

