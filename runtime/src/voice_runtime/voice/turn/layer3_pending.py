"""Stand-ins for the Layer 3 calls decided in D050, built on today's `GrievanceSession`. Delete this module when
Layer 3 lands them (after `layer3-vocabulary` merges), and call the session directly.

- `apply(..., turn_id, emergency)`: Layer 3 will take this turn's emergency verdict and re-check only when it is
  missing or does not match. Today `apply()` re-runs the rules itself, so the verdict is not passed on.
- `is_confirmation(text)`: Layer 3 will own the seal words. Today this reads the locale's `seal_phrases`, which
  the strict-xfail check `test_layer2_never_reads_seal_phrases` tracks.
- Turn IDs: Layer 3 will take Layer 2's turn ID. Today Layer 3 numbers the turns it applies, so Layer 2 predicts
  that number for a turn that applies text and issues its own for consent, emergency, and screen turns.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from voice_runtime.workflow.civic.research import find_phrase, tokens
from voice_runtime.workflow.civic.session import GrievanceSession, Snapshot, TurnEvidence


def answer_consent(session: GrievanceSession, text: str, turn_id: str) -> Snapshot:
    return session.answer_consent(text)


def grant_consent(session: GrievanceSession, turn_id: str) -> Snapshot:
    return session.grant_consent("screen")


async def apply(
    session: GrievanceSession, text: str, confidence: float, slots: Mapping[str, Any], *,
    expected_revision: int, turn_id: str, emergency: Any = None,
) -> Snapshot:
    return await session.apply(TurnEvidence(text, confidence, dict(slots)), expected_revision=expected_revision)


def is_confirmation(session: GrievanceSession, text: str) -> bool:
    words = tokens(text)
    return 0 < len(words) <= 3 and any(find_phrase(tokens(p), words) is not None for p in session.locale_cfg["seal_phrases"])


def next_turn_id(session: GrievanceSession, call_id: str, applies: bool, local: int) -> str:
    """The ID Layer 3 will give a turn that applies text; otherwise a Layer 2 ID that cannot collide with it."""
    done = int((session.turn_id or "#0").rsplit("#", 1)[-1])
    return f"{call_id}#{done + 1}" if applies else f"{call_id}#{done}.{local}"
