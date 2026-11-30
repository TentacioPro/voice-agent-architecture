"""The turn contract (D037 step 3): what this turn may say, built from a Layer 3 snapshot and the pinned definition.

A goal whose speech is `template`, and every goal at the scripted level, is spoken exactly from
`session.fallback_prompt(goal)`. Other goals at the guided or open level are worded by the LLM, which may mention
only the grounding facts and must not repeat what it already said for the same goal.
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
    avoid: tuple[str, ...] = ()  # replies already spoken for this goal: the wording must differ
    forbidden: tuple[str, ...] = ("filing_claim", "outcome_promise", "unlisted_place", "unlisted_number")


def build_contract(
    snapshot: Snapshot, definition: AgentDefinition, fallback_text: str, *,
    turn_id: str | None = None, language: str | None = None, avoid: tuple[str, ...] = (),
) -> TurnContract:
    goal = snapshot.next_goal
    llm = goal.speech == "llm" and definition.level != "scripted"
    return TurnContract(
        call_id=snapshot.call_id, turn_id=turn_id or snapshot.turn_id, revision=snapshot.revision, goal=goal,
        source="llm" if llm else "template", level=definition.level, language=language or snapshot.language,
        facts=tuple(f for f in snapshot.speakable_facts if f.grounding), fallback_text=fallback_text,
        length_cap_chars=240 if definition.level == "open" else 160, avoid=avoid,
    )
