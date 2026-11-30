"""Placeholder LLM for agents whose replies come from code.

AgentSession refuses to generate a reply without an LLM object, even when the agent overrides
`llm_node`. This object satisfies that check and fails loudly if anything ever calls it, so a
code-driven agent can never silently fall back to a model.
"""

from __future__ import annotations

from livekit.agents import llm


class CodeOnlyLLM(llm.LLM):
    @property
    def model(self) -> str:
        return "code-only"

    @property
    def provider(self) -> str:
        return "deterministic"

    def chat(self, *args, **kwargs):  # type: ignore[override]
        raise RuntimeError("CodeOnlyLLM.chat was called: this agent's replies must come from code")
