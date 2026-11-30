"""The turn contract (D037 step 3): what this turn may say, built from a Layer 3 snapshot and the pinned definition.

Phase A stub: the contract does not yet follow the goal's speech mode or the conversation level.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from voice_runtime.voice.definition import AgentDefinition, ConversationLevel
from voice_runtime.workflow.civic.session import Fact, Goal, Snapshot

ReplySource = Literal["template", "llm", "emergency_audio", "none"]


@dataclass(frozen=True)
class TurnContract:
    call_id: str
    turn_id: str
    revision: int
    goal: Goal
    source: ReplySource
    level: ConversationLevel
    language: str
    facts: tuple[Fact, ...]  # only grounding facts may name a place, number, or office
    fallback_text: str  # session.fallback_prompt(goal): exact speech and the deadline fallback
    length_cap_chars: int = 160
    forbidden: tuple[str, ...] = ("filing_claim", "outcome_promise", "unlisted_place", "unlisted_number")


def build_contract(snapshot: Snapshot, definition: AgentDefinition, fallback_text: str) -> TurnContract:
    return TurnContract(
        call_id=snapshot.call_id, turn_id=snapshot.turn_id, revision=snapshot.revision, goal=snapshot.next_goal,
        source="llm", level=definition.level, language=snapshot.language, facts=(), fallback_text=fallback_text,
    )
