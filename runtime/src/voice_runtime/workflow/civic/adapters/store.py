"""Durable Case, Transactional Outbox, Persisted Turn Transcripts, Working Memory & Post-Call Analytics Store."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from voice_runtime.workflow.civic.core.contracts import (
    AttachmentRecord,
    AuditLog,
    CaseRecord,
    CaseStatus,
    CaseStoreAdapter,
    OutboxEvent,
)


class SQLiteCaseStore(CaseStoreAdapter):
    def __init__(self, db_path: str = "data/open_voice_drafter.db") -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cases (
                    case_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    draft_revision INTEGER NOT NULL,
                    confirmation_count INTEGER NOT NULL,
                    slots_json TEXT NOT NULL,
                    formal_petition TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    attachments_json TEXT NOT NULL,
                    cluster_id TEXT,
                    external_ref TEXT,
                    external_ref_verified INTEGER NOT NULL DEFAULT 0,
                    handoff_package_json TEXT,
                    created_at_utc REAL NOT NULL,
                    updated_at_utc REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS outbox (
                    event_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    draft_revision INTEGER NOT NULL,
                    idempotency_key TEXT UNIQUE NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    created_at_utc REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_logs (
                    audit_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at_utc REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS session_turns (
                    turn_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    turn_index INTEGER NOT NULL,
                    epoch INTEGER NOT NULL,
                    active_agent_id TEXT NOT NULL,
                    asr_raw_redacted TEXT NOT NULL,
                    normalized_redacted TEXT NOT NULL,
                    agent_display_text TEXT NOT NULL,
                    sentiment_label TEXT NOT NULL,
                    frustration_score REAL NOT NULL,
                    was_fallback INTEGER NOT NULL DEFAULT 0,
                    safety_triggered INTEGER NOT NULL DEFAULT 0,
                    tools_invoked_json TEXT NOT NULL,
                    timings_json TEXT NOT NULL,
                    working_memory_json TEXT NOT NULL,
                    created_at_utc REAL NOT NULL
                );
                """
            )

    def save_case_and_outbox(self, case: CaseRecord, outbox: Optional[OutboxEvent] = None) -> None:
        now = time.time()
        case.updated_at_utc = now
        attachments_payload = [
            {
                "attachment_id": a.attachment_id,
                "filename": a.filename,
                "mime_type": a.mime_type,
                "size_bytes": a.size_bytes,
                "sha256": a.sha256,
                "consent_verified": a.consent_verified,
            }
            for a in case.attachments
        ]
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO cases (
                    case_id, session_id, status, draft_revision, confirmation_count,
                    slots_json, formal_petition, channel_id, attachments_json,
                    cluster_id, external_ref, external_ref_verified, handoff_package_json,
                    created_at_utc, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(case_id) DO UPDATE SET
                    status=excluded.status,
                    draft_revision=excluded.draft_revision,
                    confirmation_count=excluded.confirmation_count,
                    slots_json=excluded.slots_json,
                    formal_petition=excluded.formal_petition,
                    channel_id=excluded.channel_id,
                    attachments_json=excluded.attachments_json,
                    cluster_id=excluded.cluster_id,
                    external_ref=excluded.external_ref,
                    external_ref_verified=excluded.external_ref_verified,
                    handoff_package_json=excluded.handoff_package_json,
                    updated_at_utc=excluded.updated_at_utc
                """,
                (
                    case.case_id,
                    case.session_id,
                    case.status.value,
                    case.draft_revision,
                    case.confirmation_count,
                    json.dumps(case.slots),
                    case.formal_petition,
                    case.channel_id,
                    json.dumps(attachments_payload),
                    case.cluster_id,
                    case.external_ref,
                    1 if case.external_ref_verified else 0,
                    json.dumps(case.handoff_package) if case.handoff_package is not None else None,
                    case.created_at_utc,
                    case.updated_at_utc,
                ),
            )
            if outbox is not None:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO outbox (
                        event_id, case_id, draft_revision, idempotency_key,
                        event_type, payload_json, status, attempts, last_error, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        outbox.event_id,
                        outbox.case_id,
                        outbox.draft_revision,
                        outbox.idempotency_key,
                        outbox.event_type,
                        json.dumps(outbox.payload),
                        outbox.status,
                        outbox.attempts,
                        outbox.last_error,
                        outbox.created_at_utc,
                    ),
                )

    def _row_to_case(self, row: sqlite3.Row) -> CaseRecord:
        raw_atts = json.loads(row["attachments_json"] or "[]")
        atts = [AttachmentRecord(**a) for a in raw_atts]
        return CaseRecord(
            case_id=row["case_id"],
            session_id=row["session_id"],
            status=CaseStatus(row["status"]),
            draft_revision=row["draft_revision"],
            confirmation_count=row["confirmation_count"],
            slots=json.loads(row["slots_json"] or "{}"),
            formal_petition=row["formal_petition"],
            channel_id=row["channel_id"],
            attachments=atts,
            cluster_id=row["cluster_id"],
            external_ref=row["external_ref"],
            external_ref_verified=bool(row["external_ref_verified"]),
            handoff_package=json.loads(row["handoff_package_json"]) if row["handoff_package_json"] else None,
            created_at_utc=row["created_at_utc"],
            updated_at_utc=row["updated_at_utc"],
        )

    def get_case(self, case_id: str) -> Optional[CaseRecord]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
            return self._row_to_case(row) if row else None

    def list_cases(self, limit: int = 50) -> List[CaseRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM cases ORDER BY updated_at_utc DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._row_to_case(r) for r in rows]

    def fetch_pending_outbox(self, limit: int = 10) -> List[OutboxEvent]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM outbox WHERE status = 'PENDING' ORDER BY created_at_utc ASC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                OutboxEvent(
                    event_id=r["event_id"],
                    case_id=r["case_id"],
                    draft_revision=r["draft_revision"],
                    idempotency_key=r["idempotency_key"],
                    event_type=r["event_type"],
                    payload=json.loads(r["payload_json"] or "{}"),
                    status=r["status"],
                    attempts=r["attempts"],
                    last_error=r["last_error"],
                    created_at_utc=r["created_at_utc"],
                )
                for r in rows
            ]

    def update_outbox(self, event: OutboxEvent) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE outbox SET status=?, attempts=?, last_error=? WHERE event_id=?",
                (event.status, event.attempts, event.last_error, event.event_id),
            )

    def append_audit(self, entry: AuditLog) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO audit_logs (audit_id, session_id, actor_role, action, details_json, created_at_utc) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    entry.audit_id,
                    entry.session_id,
                    entry.actor_role,
                    entry.action,
                    json.dumps(entry.details_redacted),
                    entry.created_at_utc,
                ),
            )

    def list_audits(self, session_id: Optional[str] = None, limit: int = 50) -> List[AuditLog]:
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    "SELECT * FROM audit_logs WHERE session_id = ? ORDER BY created_at_utc DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM audit_logs ORDER BY created_at_utc DESC LIMIT ?", (limit,)
                ).fetchall()
            return [
                AuditLog(
                    audit_id=r["audit_id"],
                    session_id=r["session_id"],
                    actor_role=r["actor_role"],
                    action=r["action"],
                    details_redacted=json.loads(r["details_json"] or "{}"),
                    created_at_utc=r["created_at_utc"],
                )
                for r in rows
            ]

    # --- Persisted Turn Transcripts & Runtime Working Memory ---
    def record_turn(
        self,
        session_id: str,
        epoch: int,
        active_agent_id: str,
        asr_raw_redacted: str,
        normalized_redacted: str,
        agent_display_text: str,
        sentiment_label: str,
        frustration_score: float,
        was_fallback: bool,
        safety_triggered: bool,
        tools_invoked: List[Dict[str, Any]],
        timings: Dict[str, float],
        working_memory: Dict[str, Any],
    ) -> int:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(turn_index), 0) AS m FROM session_turns WHERE session_id = ?", (session_id,)
            ).fetchone()
            next_idx = int(row["m"]) + 1
            self._conn.execute(
                """
                INSERT INTO session_turns (
                    session_id, turn_index, epoch, active_agent_id,
                    asr_raw_redacted, normalized_redacted, agent_display_text,
                    sentiment_label, frustration_score, was_fallback, safety_triggered,
                    tools_invoked_json, timings_json, working_memory_json, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    next_idx,
                    epoch,
                    active_agent_id,
                    asr_raw_redacted,
                    normalized_redacted,
                    agent_display_text,
                    sentiment_label,
                    frustration_score,
                    1 if was_fallback else 0,
                    1 if safety_triggered else 0,
                    json.dumps(tools_invoked),
                    json.dumps(timings),
                    json.dumps(working_memory),
                    time.time(),
                ),
            )
            return next_idx

    def list_session_turns(self, session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM session_turns WHERE session_id = ? ORDER BY turn_index ASC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [
            {
                "turn_index": r["turn_index"],
                "epoch": r["epoch"],
                "active_agent_id": r["active_agent_id"],
                "asr_raw_redacted": r["asr_raw_redacted"],
                "normalized_redacted": r["normalized_redacted"],
                "agent_display_text": r["agent_display_text"],
                "sentiment_label": r["sentiment_label"],
                "frustration_score": r["frustration_score"],
                "was_fallback": bool(r["was_fallback"]),
                "safety_triggered": bool(r["safety_triggered"]),
                "tools_invoked": json.loads(r["tools_invoked_json"] or "[]"),
                "timings_ms": json.loads(r["timings_json"] or "{}"),
                "working_memory": json.loads(r["working_memory_json"] or "{}"),
                "created_at_utc": r["created_at_utc"],
            }
            for r in rows
        ]

    def purge_session_transient_data(self, session_id: str) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM cases WHERE session_id = ? AND status = 'DRAFT'", (session_id,))
            self._conn.execute("DELETE FROM session_turns WHERE session_id = ?", (session_id,))
            return cur.rowcount
