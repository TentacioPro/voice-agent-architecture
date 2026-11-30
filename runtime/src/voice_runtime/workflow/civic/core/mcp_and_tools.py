"""Subagent profiles (intake, emergency triage, status) and the agent-to-agent transfer the safety
guard uses on a P0 hazard. There is no human transfer: no human desk exists (spec 013).
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class SubagentProfile:
    agent_id: str
    name: str
    specialty: str
    system_prompt: str
    voice_rate: float = 1.0
    allowed_tools: List[str] = field(default_factory=list)


class AgentToolsAndMCPManager:
    def __init__(self) -> None:
        # Default specialist subagents for grievance workflows
        self.subagents: Dict[str, SubagentProfile] = {
            "intake_primary": SubagentProfile(
                agent_id="intake_primary",
                name="Primary Civic Intake Agent",
                specialty="General citizen grievance collection, slot validation, and draft preparation",
                system_prompt="Warm, concise civic intake assistant collecting grievance slots in <= 2 sentences.",
                allowed_tools=["lookup_jurisdiction", "check_duplicate_cases", "transfer_to_agent", "transfer_to_human"],
            ),
            "emergency_triage": SubagentProfile(
                agent_id="emergency_triage",
                name="Emergency Safety Triage Subagent",
                specialty="Immediate P0/P1 hazard guidance and direct emergency escalation",
                system_prompt="Calm, urgent life-safety triage agent directing caller to verified emergency services.",
                voice_rate=0.92,
                allowed_tools=["transfer_to_human", "flag_for_review", "end_call"],
            ),
            "status_tracker": SubagentProfile(
                agent_id="status_tracker",
                name="Case Status & Follow-Up Subagent",
                specialty="Lookup existing grievance status, handoff receipts, and cluster updates",
                system_prompt="Concise status assistant reading back verified case status and reference IDs at 0.75x speed.",
                voice_rate=0.85,
                allowed_tools=["lookup_case_status", "transfer_to_agent", "transfer_to_human"],
            ),
        }
        self.active_agent_by_session: Dict[str, str] = {}
        self.transfer_history: List[Dict[str, Any]] = []

    def get_active_agent(self, session_id: str) -> SubagentProfile:
        aid = self.active_agent_by_session.get(session_id, "intake_primary")
        return self.subagents.get(aid, self.subagents["intake_primary"])

    def transfer_to_agent(self, session_id: str, target_agent_id: str, reason: str, carried_slots: Dict[str, Any]) -> Dict[str, Any]:
        if target_agent_id not in self.subagents:
            raise KeyError(f"Unknown subagent: {target_agent_id}")
        prev = self.active_agent_by_session.get(session_id, "intake_primary")
        self.active_agent_by_session[session_id] = target_agent_id
        record = {
            "transfer_id": f"XFER-{uuid.uuid4().hex[:8].upper()}",
            "type": "agent_transfer",
            "session_id": session_id,
            "from_agent": prev,
            "to_agent": target_agent_id,
            "reason": reason,
            "carried_slot_keys": list(carried_slots.keys()),
            "ts_utc": time.time(),
        }
        self.transfer_history.append(record)
        return record

