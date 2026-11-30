"""Provider choices by name (D044, D050): the definition names its text-to-speech provider and turn detector, and
the worker builds them from these tables, so a swap is a definition change, not a code change. Plugins are
imported only when built, and building one makes no network call.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from voice_runtime.voice.definition import AgentDefinition, ReleaseRefused

DETECTORS = Path(__file__).resolve().parent / "data" / "turn_detectors.yaml"


def _sarvam_tts(cfg: Mapping[str, Any], lang: str) -> Any:
    from livekit.plugins import sarvam

    return sarvam.TTS(target_language_code=cfg.get("language", f"{lang}-IN"), model=cfg.get("model", "bulbul:v3"),
                      speaker=cfg.get("speaker", "kavitha"), pace=float(cfg.get("pace", 1.0)))


def _cartesia_tts(cfg: Mapping[str, Any], lang: str) -> Any:
    from livekit.plugins import cartesia

    extra = {"voice": cfg["voice"]} if cfg.get("voice") else {}
    return cartesia.TTS(model=cfg.get("model", "sonic-3"), language=cfg.get("language", lang), **extra)


TTS_PROVIDERS: dict[str, Callable[[Mapping[str, Any], str], Any]] = {"sarvam": _sarvam_tts, "cartesia": _cartesia_tts}


def _sarvam_stt(cfg: Mapping[str, Any], lang: str) -> Any:
    from livekit.plugins import sarvam

    return sarvam.STT(language=cfg.get("language", f"{lang}-IN"), model=cfg.get("model", "saaras:v3"),
                      mode=cfg.get("mode", "transcribe"), keyterms=cfg.get("keyterms") or None,
                      high_vad_sensitivity=cfg.get("high_vad_sensitivity"))


def _deepgram_stt(cfg: Mapping[str, Any], lang: str) -> Any:
    from livekit.plugins import deepgram

    return deepgram.STT(model=cfg.get("model", "nova-3"), language=cfg.get("language", lang))


def _sarvam_llm(cfg: Mapping[str, Any]) -> Any:
    from livekit.plugins import sarvam

    return sarvam.LLM(model=cfg.get("model", "sarvam-105b"), temperature=float(cfg.get("temperature", 0.2)),
                      max_tokens=int(cfg.get("max_tokens", 160)))


def _openai_llm(cfg: Mapping[str, Any]) -> Any:
    from livekit.plugins import openai

    return openai.LLM(model=cfg.get("model", "gpt-4.1-mini"), temperature=float(cfg.get("temperature", 0.2)))


STT_PROVIDERS: dict[str, Callable[[Mapping[str, Any], str], Any]] = {"sarvam": _sarvam_stt, "deepgram": _deepgram_stt}
LLM_PROVIDERS: dict[str, Callable[[Mapping[str, Any]], Any]] = {"sarvam": _sarvam_llm, "openai": _openai_llm}


@cache
def detectors() -> dict[str, tuple[str, ...]]:
    raw = yaml.safe_load(DETECTORS.read_text(encoding="utf-8"))
    return {k: tuple(v.get("languages", [])) for k, v in raw["detectors"].items()}


def check_definition(definition: AgentDefinition) -> None:
    """Refuse an unknown provider or a turn detector that does not support the definition's language."""
    for kind, cfg, table in (("tts", definition.tts, TTS_PROVIDERS), ("stt", definition.stt, STT_PROVIDERS),
                             ("llm", definition.llm, LLM_PROVIDERS)):
        provider = str(cfg.get("provider", ""))
        if provider not in table:
            raise ReleaseRefused(f"unknown {kind} provider {provider!r}; known: {sorted(table)}")
    langs = detectors().get(definition.turn_detection)
    if langs is None:
        raise ReleaseRefused(f"unknown turn detector {definition.turn_detection!r}; known: {sorted(detectors())}")
    if "*" not in langs and definition.language not in langs:
        raise ReleaseRefused(f"turn detector {definition.turn_detection!r} does not list language {definition.language!r}")


def build_tts(definition: AgentDefinition) -> Any:
    check_definition(definition)
    return TTS_PROVIDERS[definition.tts["provider"]](definition.tts, definition.language)


def turn_detection_for(definition: AgentDefinition) -> Any:
    check_definition(definition)
    if definition.turn_detection == "multilingual":
        from livekit.agents import inference  # LiveKit Model License; built into livekit-agents 1.8.12+

        return inference.TurnDetector()
    return definition.turn_detection


def build_stt(definition: AgentDefinition) -> Any:
    check_definition(definition)
    return STT_PROVIDERS[definition.stt["provider"]](definition.stt, definition.language)


def build_llm(cfg: Mapping[str, Any]) -> Any:
    provider = str(cfg.get("provider", "sarvam"))
    if provider not in LLM_PROVIDERS:
        raise ReleaseRefused(f"unknown llm provider {provider!r}; known: {sorted(LLM_PROVIDERS)}")
    return LLM_PROVIDERS[provider](cfg)


def turn_handling(definition: AgentDefinition) -> Any:
    """LiveKit turn handling from the definition: the detector, then endpointing and interruption settings."""
    from livekit.agents import TurnHandlingOptions

    t = definition.turn
    interruption = {"enabled": True, "mode": "vad", "min_duration": 0.5, "min_words": 1,
                    "resume_false_interruption": True, "false_interruption_timeout": 2.0,
                    "backchannel_boundary": (1.0, 1.0), **(t.get("interruption") or {})}
    if isinstance(interruption.get("backchannel_boundary"), list):
        interruption["backchannel_boundary"] = tuple(interruption["backchannel_boundary"])
    return TurnHandlingOptions(
        turn_detection=turn_detection_for(definition),
        endpointing={"mode": "fixed", "min_delay": 0.5, "max_delay": 3.0, **(t.get("endpointing") or {})},
        interruption=interruption,  # type: ignore[typeddict-item]
        preemptive_generation={"enabled": False},  # the runner owns every reply
    )
