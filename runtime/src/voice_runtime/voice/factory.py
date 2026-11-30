"""Build an AgentSession + Agent from a frozen per-call config snapshot.

The snapshot comes from the studio API (the published revision, or a draft for test calls) and
is never re-read during the call, so a publish mid-call cannot change a live call.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from livekit.agents import TurnHandlingOptions

ARCHITECTURES = ("civic_flow", "rag_llm")


def turn_handling_from(cfg: dict[str, Any], vad_available: bool) -> TurnHandlingOptions:
    t = cfg.get("turn", {})
    detection = t.get("detection", "stt")
    turn_detection: Any = detection
    if detection == "multilingual":
        # LiveKit's turn-detector model: LiveKit Model License, allowed only with LiveKit Agents.
        from livekit.plugins.turn_detector.multilingual import MultilingualModel

        turn_detection = MultilingualModel()
    elif detection == "vad" and not vad_available:
        turn_detection = "stt"
    interruption = {
        "enabled": True,
        "mode": "vad",  # "adaptive" needs LiveKit Cloud inference; we self-host
        "min_duration": 0.5,
        "min_words": 1,
        "resume_false_interruption": True,
        "false_interruption_timeout": 2.0,
        "backchannel_boundary": (1.0, 1.0),
        **t.get("interruption", {}),
    }
    if isinstance(interruption.get("backchannel_boundary"), list):
        interruption["backchannel_boundary"] = tuple(interruption["backchannel_boundary"])
    return TurnHandlingOptions(
        turn_detection=turn_detection,
        endpointing={"mode": "fixed", "min_delay": 0.5, "max_delay": 3.0, **t.get("endpointing", {})},
        interruption=interruption,  # type: ignore[typeddict-item]
        preemptive_generation={"enabled": bool(t.get("preemptive_generation", False))},
    )


def build_llm(cfg: dict[str, Any]):
    l = cfg.get("llm", {})
    if l.get("provider", "sarvam") != "sarvam":
        raise ValueError(f"unsupported llm provider {l.get('provider')}")
    from livekit.plugins import sarvam

    return sarvam.LLM(model=l.get("model", "sarvam-105b"), temperature=float(l.get("temperature", 0.2)),
                      max_tokens=int(l.get("max_tokens", 160)))


def build_agent(arch: str, *, call_id: str, cfg: dict[str, Any], on_decision: Callable, llm_impl=None, engine=None):
    if arch == "civic_flow":
        from voice_runtime.voice.agents.civic import CivicAgent
        from voice_runtime.workflow.civic.engine import CivicEngine

        return CivicAgent(call_id=call_id, config=cfg, engine=engine or CivicEngine(), on_decision=on_decision)
    if arch == "rag_llm":
        from voice_runtime.voice.agents.helpline import HelplineAgent

        return HelplineAgent(call_id=call_id, config=cfg, on_decision=on_decision,
                             llm_impl=llm_impl if llm_impl is not None else build_llm(cfg))
    raise ValueError(f"unknown architecture {arch!r}; known: {ARCHITECTURES}")


def provider_summary(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "stt": {"class": "livekit.plugins.sarvam.STT", **{k: cfg.get("stt", {}).get(k) for k in ("model", "mode")}},
        "tts": {"class": "livekit.plugins.sarvam.TTS", **{k: cfg.get("tts", {}).get(k) for k in ("model", "speaker", "pace")}},
        "vad": {"class": "livekit.plugins.silero.VAD"},
        "llm": ({"class": "livekit.plugins.sarvam.LLM", "model": cfg.get("llm", {}).get("model")}
                if cfg.get("architecture") == "rag_llm" else {"class": "runtime.agents.code_only_llm.CodeOnlyLLM"}),
        "turn_detection": cfg.get("turn", {}).get("detection", "stt"),
        "sarvam_key_present": bool(os.environ.get("SARVAM_API_KEY")),
    }
