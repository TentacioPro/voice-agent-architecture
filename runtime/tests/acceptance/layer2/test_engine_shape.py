"""One worker, and the engine split from the agent definition (D044).

Bugs caught: two workers with their own session setup, deadlines, and tracing drift apart; the turn engine
reaches into the civic domain's internals instead of the state API.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import voice_runtime.voice as voice_pkg

pytestmark = pytest.mark.layer2

ROOT = Path(voice_pkg.__file__).parent


def test_the_voice_package_has_one_worker_entrypoint():
    entries = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*.py")
               for _ in range(p.read_text(encoding="utf-8").count(".rtc_session("))]
    assert len(entries) == 1, f"worker entrypoints: {entries}"


def test_the_turn_engine_uses_only_the_state_api():
    """voice/turn may import the Layer 3 seam (session types, protocol) and data readers, nothing deeper."""
    allowed = ("voice_runtime.workflow.protocol", "voice_runtime.workflow.civic.session",
               "voice_runtime.workflow.civic.research")
    bad = []
    for p in (ROOT / "turn").rglob("*.py"):
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("voice_runtime.workflow"):
                if node.module not in allowed:
                    bad.append(f"{p.name}: {node.module}")
    assert bad == [], bad
    runner = (ROOT / "turn" / "runner.py").read_text(encoding="utf-8")
    assert "orchestrator" not in runner and "CivicEngine" not in runner
    assert not (ROOT / "agents" / "code_only_llm.py").exists(), "the code-only LLM placeholder is still in use"
