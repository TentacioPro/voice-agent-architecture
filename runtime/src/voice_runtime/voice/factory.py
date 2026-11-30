"""Layer 4's import path for the helpline LLM (`studio_platform/evals/runner.py`). Agents are built by the merged
worker from the definition (`voice/providers.py`); remove this module when Layer 4's cycle rewires its import."""

from __future__ import annotations

from typing import Any

from voice_runtime.voice import providers


def build_llm(cfg: dict[str, Any]) -> Any:
    return providers.build_llm(cfg.get("llm", {}))
