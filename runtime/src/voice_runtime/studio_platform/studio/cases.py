"""Case lifecycle with allowed transitions enforced in one place (iteration 6, milestone G).

DRAFT -> SEALED -> QUEUED -> SENT -> ACKNOWLEDGED -> IN_PROGRESS -> RESOLVED | REJECTED
SEALED -> HANDED_OFF; QUEUED/SENT -> FAILED -> QUEUED (retry) | DLQ; open -> ESCALATED.

There is no VERIFIED state. ACKNOWLEDGED needs an office reference taken from an office reply,
and nothing in this repo reads office replies yet, so no code path can reach it automatically.
Sandbox sends stop at SENT with sandbox=1 and no reference.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from voice_runtime.studio_platform.studio.db import DB, now

ALLOWED = {
    "DRAFT": {"SEALED"},
    "SEALED": {"QUEUED", "HANDED_OFF", "ESCALATED"},
    "QUEUED": {"SENT", "FAILED", "ESCALATED"},
    "SENT": {"ACKNOWLEDGED", "FAILED", "ESCALATED"},
    "FAILED": {"QUEUED", "DLQ"},
    "DLQ": {"QUEUED"},
    "ACKNOWLEDGED": {"IN_PROGRESS", "RESOLVED", "REJECTED", "ESCALATED"},
    "IN_PROGRESS": {"RESOLVED", "REJECTED", "ESCALATED"},
    "ESCALATED": {"QUEUED", "HANDED_OFF"},
    "HANDED_OFF": set(),
    "RESOLVED": set(),
    "REJECTED": set(),
}


class TransitionError(ValueError):
    pass


def transition(db: DB, case_id: str, to: str, *, actor: str, reason: str,
               evidence: Optional[Dict[str, Any]] = None, office_reference: Optional[str] = None) -> Dict[str, Any]:
    with db.tx() as c:
        row = c.execute("SELECT status FROM cases WHERE id=?", (case_id,)).fetchone()
        if not row:
            raise TransitionError(f"no case {case_id}")
        frm = row["status"]
        if to not in ALLOWED.get(frm, set()):
            raise TransitionError(f"{frm} -> {to} not allowed")
        if to == "ACKNOWLEDGED" and not office_reference:
            raise TransitionError("ACKNOWLEDGED needs an office reference from an office reply")
        c.execute("UPDATE cases SET status=?, updated_at=?, office_reference=COALESCE(?, office_reference) WHERE id=?",
                  (to, now(), office_reference, case_id))
        c.execute("INSERT INTO case_transitions(case_id, from_status, to_status, actor, reason, evidence, at) VALUES (?,?,?,?,?,?,?)",
                  (case_id, frm, to, actor, reason, json.dumps(evidence or {}, ensure_ascii=False), now()))
    return {"case_id": case_id, "from": frm, "to": to}


def create_sealed_case(db: DB, *, case: Dict[str, Any], call_id: str, agent_id: str, sandbox: bool) -> bool:
    """Insert a case the caller sealed with two confirmations. Idempotent on case id."""
    t = now()
    with db.tx() as c:
        if c.execute("SELECT 1 FROM cases WHERE id=?", (case["case_id"],)).fetchone():
            return False
        c.execute(
            "INSERT INTO cases(id, call_id, agent_id, status, slots, petition, channel_id, sandbox, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (case["case_id"], call_id, agent_id, "SEALED", json.dumps(case.get("slots") or {}, ensure_ascii=False),
             case.get("formal_petition") or "", case.get("channel_id"), 1 if sandbox else 0, t, t))
        c.execute("INSERT INTO case_transitions(case_id, from_status, to_status, actor, reason, evidence, at) VALUES (?,?,?,?,?,?,?)",
                  (case["case_id"], "DRAFT", "SEALED", "caller", "double spoken confirmation counted by the flow engine",
                   json.dumps({"call_id": call_id, "confirmation_count": case.get("confirmation_count")}), t))
    return True
