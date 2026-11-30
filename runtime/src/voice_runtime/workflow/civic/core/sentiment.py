"""Real-Time Caller Sentiment & Frustration Analyzer (Zero-Dependency CPU Fast Path).

Tracks per-turn caller sentiment ('positive', 'neutral', 'confused', 'frustrated', 'urgent_distress')
and frustration score (0.0..1.0) so VoiceOrchestrator can adapt empathy or offer warm human handoff.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class SentimentSnapshot:
    label: str  # positive | neutral | confused | frustrated | urgent_distress
    frustration_score: float  # 0.0 .. 1.0
    recommend_empathy: bool
    recommend_human_handoff: bool


_FRUSTRATED_CUES = (
    "useless", "stupid", "ridiculous", "fed up", "sick of", "tired of",
    "nobody listens", "waste of time", "speak to a human", "real person",
    "human agent", "already told you", "stop asking", "terrible", "worst",
    "angry", "frustrated", "nonsense",
)
_CONFUSED_CUES = (
    "don't understand", "dont understand", "confused", "what do you mean",
    "repeat that", "huh", "pardon", "unclear", "slow down",
)
_URGENT_CUES = (
    "emergency", "urgent", "immediately", "dangerous", "overflowing",
    "flooding", "no water for days", "kids", "elderly", "hospital",
)
_POSITIVE_CUES = (
    "thank you", "thanks", "great", "helpful", "appreciate", "perfect", "good",
)


class CallerSentimentAnalyzer:
    def __init__(self) -> None:
        self._consecutive_frustrated: Dict[str, int] = {}

    def analyze(self, session_id: str, text: str) -> SentimentSnapshot:
        lowered = (text or "").lower().strip()
        frust_hits = sum(1 for c in _FRUSTRATED_CUES if c in lowered)
        conf_hits = sum(1 for c in _CONFUSED_CUES if c in lowered)
        urg_hits = sum(1 for c in _URGENT_CUES if c in lowered)
        pos_hits = sum(1 for c in _POSITIVE_CUES if c in lowered)

        if frust_hits > 0:
            streak = self._consecutive_frustrated.get(session_id, 0) + 1
            self._consecutive_frustrated[session_id] = streak
            score = min(1.0, 0.55 + 0.2 * frust_hits + 0.1 * (streak - 1))
            return SentimentSnapshot(
                label="frustrated",
                frustration_score=round(score, 2),
                recommend_empathy=True,
                recommend_human_handoff=(streak >= 2 or "human" in lowered or "real person" in lowered),
            )

        self._consecutive_frustrated[session_id] = 0
        if urg_hits > 0:
            return SentimentSnapshot(
                label="urgent_distress",
                frustration_score=0.5,
                recommend_empathy=True,
                recommend_human_handoff=False,
            )
        if conf_hits > 0:
            return SentimentSnapshot(
                label="confused",
                frustration_score=0.35,
                recommend_empathy=True,
                recommend_human_handoff=False,
            )
        if pos_hits > 0:
            return SentimentSnapshot(
                label="positive",
                frustration_score=0.05,
                recommend_empathy=False,
                recommend_human_handoff=False,
            )
        return SentimentSnapshot(
            label="neutral",
            frustration_score=0.1,
            recommend_empathy=False,
            recommend_human_handoff=False,
        )

    def reset_session(self, session_id: str) -> None:
        self._consecutive_frustrated.pop(session_id, None)
