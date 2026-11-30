"""What a call runs: the runtime release and the published agent definition, pinned once at call start (D044).

The engine (deadlines, playback gate, guards, emergency audio, the turn order) belongs to the runtime
release and is the same for every agent. The agent definition says which domain plug-in, conversation
level (D043), and language profile a published agent uses. A call resolves both once and never re-reads
them, so a publish mid-call cannot change a live call.

Phase A: signatures only. `pin_call` resolves the definition but the runner does not yet hold the pin.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

ConversationLevel = Literal["scripted", "guided", "open"]
DEFAULT_LEVEL: ConversationLevel = "guided"


@dataclass(frozen=True)
class Deadlines:
    """Stage safety ceilings from the Layer 2 launch decisions (D022). Read from the release, never as literals."""

    asr_final_ms: int = 300
    llm_first_phrase_ms: int = 400
    tts_first_audio_ms: int = 200
    first_audio_gate_ms: int = 500
    substantive_gate_ms: int = 900


@dataclass(frozen=True)
class RuntimeRelease:
    id: str
    deadlines: Deadlines = field(default_factory=Deadlines)
    providers: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentDefinition:
    agent_id: str
    version: str
    architecture: str = "civic_flow"
    plugin: str = "civic"
    level: ConversationLevel = DEFAULT_LEVEL
    language: str = "ta"

    @classmethod
    def from_config(cls, agent_id: str, version: str, cfg: Mapping[str, Any]) -> AgentDefinition:
        """A published Studio snapshot -> a definition. An absent level is `guided` (D043)."""
        return cls(agent_id, version, cfg.get("architecture", "civic_flow"), cfg.get("plugin", "civic"),
                   cfg.get("level", DEFAULT_LEVEL), cfg.get("language", "ta")[:2])


@dataclass(frozen=True)
class CallPin:
    call_id: str
    release: RuntimeRelease
    definition: AgentDefinition


def pin_call(call_id: str, release: RuntimeRelease, resolve: Callable[[], AgentDefinition]) -> CallPin:
    """Resolve the published definition once, at call start."""
    return CallPin(call_id, release, resolve())
