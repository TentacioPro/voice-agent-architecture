"""What a call runs: the runtime release and the published agent definition, pinned once at call start (D044).

The engine (deadlines, playback gate, guards, emergency audio, the turn order) belongs to the runtime
release and is the same for every agent. The agent definition says which domain plug-in, conversation
level (D043), language profile, text-to-speech provider, and turn detector a published agent uses. A call
resolves both once and never re-reads them, so a publish mid-call cannot change a live call.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

ConversationLevel = Literal["scripted", "guided", "open"]
DEFAULT_LEVEL: ConversationLevel = "guided"


class ReleaseRefused(RuntimeError):
    """The release or the call's definition cannot run: a missing clip, an excluded agent, an unknown provider."""


@dataclass(frozen=True)
class Deadlines:
    """Stage safety ceilings from the Layer 2 launch decisions (D022). Read from the release, never as literals."""

    asr_final_ms: int = 300
    llm_first_phrase_ms: int = 400
    tts_first_audio_ms: int = 200
    first_audio_gate_ms: int = 500
    substantive_gate_ms: int = 900
    ack_by_ms: int = 450  # after the last word: play an acknowledgement if no audio has started (D050)


@dataclass(frozen=True)
class ClipRef:
    """One prerecorded emergency clip, pinned in the release (D050)."""

    guidance_id: str
    language: str
    file: str
    version: str
    sha256: str
    template_id: str = "emergency.hold"
    review: str = "needs_tamil_review"
    status: Literal["lab-only", "reviewed"] = "lab-only"  # only a reviewed clip may ship outside the lab


@dataclass(frozen=True)
class RuntimeRelease:
    id: str
    stage: Literal["lab", "staging", "production"] = "lab"
    deadlines: Deadlines = field(default_factory=Deadlines)
    providers: Mapping[str, str] = field(default_factory=dict)
    architectures: tuple[str, ...] = ("civic_flow",)  # the civic release excludes the helpline (D050)
    emergency_clips: tuple[ClipRef, ...] = ()
    languages: tuple[str, ...] = ("ta", "en")
    default_agent: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_manifest(cls, path: Path) -> RuntimeRelease:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls(
            id=str(raw["id"]), stage=raw.get("stage", "lab"), deadlines=Deadlines(**(raw.get("deadlines") or {})), providers=raw.get("providers") or {},
            architectures=tuple(raw.get("architectures") or ("civic_flow",)),
            emergency_clips=tuple(ClipRef(**c) for c in raw.get("emergency_clips") or ()),
            languages=tuple(raw.get("languages") or ("ta", "en")), default_agent=raw.get("default_agent") or {},
        )


@dataclass(frozen=True)
class AgentDefinition:
    agent_id: str
    version: str
    architecture: str = "civic_flow"
    plugin: str = "civic"
    level: ConversationLevel = DEFAULT_LEVEL
    language: str = "ta"
    tts: Mapping[str, Any] = field(default_factory=lambda: {"provider": "sarvam"})
    turn_detection: str = "vad"
    stt: Mapping[str, Any] = field(default_factory=lambda: {"provider": "sarvam"})
    llm: Mapping[str, Any] = field(default_factory=lambda: {"provider": "sarvam"})
    turn: Mapping[str, Any] = field(default_factory=dict)  # endpointing and interruption settings
    understanding: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_config(cls, agent_id: str, version: str, cfg: Mapping[str, Any]) -> AgentDefinition:
        """A published Studio snapshot -> a definition. An absent level is `guided` (D043)."""
        turn = dict(cfg.get("turn") or {})
        return cls(agent_id, version, cfg.get("architecture", "civic_flow"), cfg.get("plugin", "civic"),
                   cfg.get("level", DEFAULT_LEVEL), cfg.get("language", "ta")[:2],
                   {"provider": "sarvam", **(cfg.get("tts") or {})}, turn.pop("detection", "vad"),
                   {"provider": "sarvam", **(cfg.get("stt") or {})}, {"provider": "sarvam", **(cfg.get("llm") or {})},
                   turn, dict(cfg.get("understanding") or {}))


@dataclass(frozen=True)
class CallPin:
    call_id: str
    release: RuntimeRelease
    definition: AgentDefinition


def pin_call(call_id: str, release: RuntimeRelease, resolve: Callable[[], AgentDefinition]) -> CallPin:
    """Resolve the published definition once, at call start, and refuse one the release cannot run."""
    from voice_runtime.voice.providers import check_definition

    definition = resolve()
    if definition.architecture not in release.architectures:
        raise ReleaseRefused(f"architecture {definition.architecture} is not in release {release.id}: {release.architectures}")
    check_definition(definition)
    return CallPin(call_id, release, definition)
