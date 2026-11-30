"""Facade over build 5's civic orchestrator, used by the LiveKit civic agent and the eval runner.

Only text goes in: speech-to-text, VAD, turn-taking and TTS now belong to LiveKit Agents.
The orchestrator's own audio adapters (RMS VAD, regex end of turn, batch ASR) are never fed audio.
"""

from __future__ import annotations

import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from voice_runtime.workflow.civic.adapters.llm import LocalTemplatePlannerLLM
from voice_runtime.workflow.civic.adapters.store import SQLiteCaseStore
from voice_runtime.workflow.civic.core.contracts import TranscriptEvent
from voice_runtime.workflow.civic.core.mcp_and_tools import AgentToolsAndMCPManager
from voice_runtime.workflow.civic.core.orchestrator import VoiceOrchestrator

ASSETS = Path(__file__).resolve().parent / "assets"

# Build 5 names the sealed state APPROVED. The studio shows it as SEALED: sealed by the
# caller's double confirmation, not yet handed to any office.
STATUS_ALIASES = {"APPROVED": "SEALED"}


def _yaml(rel: str) -> Dict[str, Any]:
    return yaml.safe_load((ASSETS / rel).read_text(encoding="utf-8"))


class CivicEngine:
    """One engine per worker process; sessions are keyed by call id."""

    def __init__(self, db_path: str = ":memory:", overrides: Optional[Dict[str, Any]] = None) -> None:
        providers = _yaml("config/providers.yaml")
        overrides = overrides or {}
        locale = _yaml(providers["active_locale"])
        persona = overrides.get("persona") or {}
        if persona:
            locale.setdefault("conversational_persona", {}).update(persona)
        self.store = SQLiteCaseStore(db_path=db_path)
        self.orch = VoiceOrchestrator(
            workflow_cfg=_yaml(providers["active_workflow"]),
            locale_cfg=locale,
            vocab_pack=_yaml(providers["active_vocab_pack"]),
            channel_cfg=_yaml(providers["active_channel"]),
            store=self.store,
            llm=LocalTemplatePlannerLLM(),
            tools_mcp=AgentToolsAndMCPManager(),
        )

    def grant_consent(self, session_id: str) -> None:
        self.orch.grant_consent(session_id)

    def withdraw_and_wipe(self, session_id: str) -> Dict[str, Any]:
        return self.orch.withdraw_consent_and_wipe(session_id)

    def consent_given(self, session_id: str) -> bool:
        return self.orch.privacy.assert_consent(session_id)

    async def turn(self, session_id: str, text: str, confidence: float = 0.9, hints: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ev = TranscriptEvent(
            asr_raw=text,
            asr_final=text,
            is_final=True,
            conf=confidence,
            speech_end_ns=time.monotonic_ns(),
            epoch=self.orch.get_coordinator(session_id).epoch,
        )
        res = await self.orch.process_utterance(session_id=session_id, transcript=ev, slot_hints=hints)
        out = asdict(res)
        out["case_status_display"] = STATUS_ALIASES.get(out.get("case_status") or "", out.get("case_status"))
        return out

    def case(self, case_id: str) -> Optional[Dict[str, Any]]:
        c = self.store.get_case(case_id)
        if not c:
            return None
        d = asdict(c)
        d["status"] = c.status.value
        return d
