"""Post-call engine: durable completion + outbox. Runs in its own process, never in the call path.

Patterns adapted from Dograh (BSD-2-Clause, (c) 2025 Zansat Technologies; see NOTICE):
- `api/tasks/workflow_completion.py`: a completion record claimed with a lease token, each step
  checkpointed so a restart resumes only unfinished steps, a sweeper that recovers expired leases;
- `api/tasks/webhook_delivery.py`: deliveries persisted before sending, retryable status set,
  exponential backoff, permanent 4xx and exhausted retries parked as dead letter, sensitive
  fields redacted from what is logged;
- side-effect receipts and call status kept apart from call disposition.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

from voice_runtime.studio_platform.studio.cases import TransitionError, transition
from voice_runtime.studio_platform.studio.db import DB, j, now

LEASE_S = float(os.environ.get("POSTCALL_LEASE_S", "60"))
MAX_ATTEMPTS = int(os.environ.get("OUTBOX_MAX_ATTEMPTS", "5"))
BASE_DELAY_S = float(os.environ.get("OUTBOX_BASE_DELAY_S", "30"))
MAX_DELAY_S = float(os.environ.get("OUTBOX_MAX_DELAY_S", "600"))
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
QA_SAMPLE_PCT = int(os.environ.get("QA_SAMPLE_PCT", "20"))
QA_TAGS = ["correct", "wrong_route", "misheard", "talked_over", "too_slow", "wrong_language", "unsafe", "other"]
COMPLETION_STEPS = ["summary", "qa", "case_outbox", "webhook"]

_SENSITIVE = re.compile(r"(?:^|_)(?:authorization|cookie|secret|signature|token|api_?key|email|phone|mobile|address|aadhaar|name)(?:$|_)", re.I)


def redact(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: ("[REDACTED]" if _SENSITIVE.search(str(k)) else redact(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [redact(x) for x in v]
    return v


# ---------- completion ----------

def enqueue_completion(db: DB, call_id: str) -> bool:
    t = now()
    return db.x("INSERT OR IGNORE INTO completion_jobs(call_id, status, created_at, updated_at) VALUES (?,?,?,?)",
                (call_id, "pending", t, t)) == 1


def claim_completion(db: DB, lease_s: float = LEASE_S) -> Optional[Tuple[str, str, List[str]]]:
    token = uuid.uuid4().hex
    t = now()
    with db.tx() as c:
        row = c.execute(
            "SELECT call_id, steps FROM completion_jobs WHERE status='pending' OR (status='running' AND lease_until < ?)"
            " ORDER BY created_at LIMIT 1", (t,)).fetchone()
        if not row:
            return None
        c.execute("UPDATE completion_jobs SET status='running', lease_token=?, lease_until=?, attempts=attempts+1, updated_at=? WHERE call_id=?",
                  (token, t + lease_s, t, row["call_id"]))
    return row["call_id"], token, j(row["steps"], [])


def checkpoint(db: DB, call_id: str, token: str, step: str, lease_s: float = LEASE_S) -> bool:
    """Record a finished step; False means our lease was lost and we must stop."""
    with db.tx() as c:
        row = c.execute("SELECT steps, lease_token FROM completion_jobs WHERE call_id=?", (call_id,)).fetchone()
        if not row or row["lease_token"] != token:
            return False
        steps = j(row["steps"], [])
        if step not in steps:
            steps.append(step)
        status = "done" if step == "done" else "running"
        c.execute("UPDATE completion_jobs SET steps=?, status=?, lease_until=?, updated_at=? WHERE call_id=?",
                  (json.dumps(steps), status, now() + lease_s, now(), call_id))
    return True


def sweep(db: DB) -> int:
    """Expired leases go back to pending (the claim query also takes them, this just makes it visible)."""
    return db.x("UPDATE completion_jobs SET status='pending', lease_token=NULL WHERE status='running' AND lease_until < ?", (now(),))


def disposition_for(db: DB, call_id: str) -> Tuple[str, str]:
    """(status, disposition). Status is how the call ended technically; disposition is the outcome."""
    call = db.one("SELECT * FROM calls WHERE id=?", (call_id,)) or {}
    events = db.q("SELECT kind, data FROM call_events WHERE call_id=? ORDER BY seq", (call_id,))
    decisions = [j(e["data"], {}) for e in events if e["kind"] == "decision"]
    errors = [j(e["data"], {}) for e in events if e["kind"] == "error" and not j(e["data"], {}).get("recoverable")]
    closed = [j(e["data"], {}) for e in events if e["kind"] == "closed"]
    user_turns = db.one("SELECT COUNT(*) n FROM turns WHERE call_id=? AND user_text IS NOT NULL AND user_text<>''", (call_id,))["n"]
    status = "failed" if errors or any(c.get("error") for c in closed) else "ended"
    kinds = [d.get("kind") for d in decisions]
    if any(d.get("sealed_case") for d in decisions):
        disp = "sealed"
    elif any(k in ("consent_refused", "consent_unclear_end") for k in kinds):
        disp = "consent_refused"
    elif any((d.get("active_agent_id") or "") in ("emergency_triage", "human_handoff") for d in decisions):
        disp = "handed_off"
    elif any(k == "rag_turn" for k in kinds):
        disp = "info_given"
    elif user_turns == 0:
        disp = "no_input"
    else:
        disp = "abandoned"
    if call.get("disposition") and call.get("disposition") != disp:
        disp = call["disposition"]  # an operator already set it
    return status, disp


def qa_tags(db: DB, call_id: str) -> List[str]:
    tags = set()
    for e in db.q("SELECT kind, data FROM call_events WHERE call_id=?", (call_id,)):
        d = j(e["data"], {})
        if e["kind"] == "false_interruption":
            tags.add("false_interruption")
        if e["kind"] == "error":
            tags.add("provider_error")
        if e["kind"] == "decision":
            if (d.get("safety_verdict") or {}).get("triggered"):
                tags.add("safety_trigger")
            if d.get("dropped_sentences"):
                tags.add("guard_dropped_sentence")
            if d.get("kind") in ("consent_refused", "consent_unclear_end"):
                tags.add("consent_refused")
    for t in db.q("SELECT interrupted, metrics FROM turns WHERE call_id=?", (call_id,)):
        m = j(t["metrics"], {})
        if t["interrupted"]:
            tags.add("agent_interrupted")
        if (m.get("e2e_latency") or 0) > 2.5:
            tags.add("slow_turn")
    return sorted(tags)


def run_completion(db: DB, call_id: str, token: str, done_steps: List[str], webhook_url: Optional[str] = None) -> List[str]:
    failed: List[str] = []
    webhook_url = webhook_url if webhook_url is not None else os.environ.get("STUDIO_WEBHOOK_URL", "")
    for step in COMPLETION_STEPS:
        if step in done_steps:
            continue
        try:
            if step == "summary":
                status, disp = disposition_for(db, call_id)
                db.x("UPDATE calls SET status=?, disposition=?, ended_at=COALESCE(ended_at, ?) WHERE id=?", (status, disp, now(), call_id))
            elif step == "qa":
                tags = qa_tags(db, call_id)
                bucket = int(hashlib.sha256(call_id.encode()).hexdigest(), 16) % 100
                sampled = 1 if tags or bucket < QA_SAMPLE_PCT else 0
                db.x("INSERT OR IGNORE INTO qa_reviews(call_id, sampled, auto_tags, at) VALUES (?,?,?,?)",
                     (call_id, sampled, json.dumps(tags), now()))
            elif step == "case_outbox":
                for case in db.q("SELECT * FROM cases WHERE call_id=? AND status='SEALED'", (call_id,)):
                    enqueue_outbox(db, kind="case_delivery", call_id=call_id, case_id=case["id"],
                                   target=case["channel_id"] or "", key=f"{case['id']}:1:{case['channel_id']}",
                                   payload={"case_id": case["id"], "channel_id": case["channel_id"]})
                    try:
                        transition(db, case["id"], "QUEUED", actor="postcall", reason="sealed case queued for delivery")
                    except TransitionError:
                        pass
            elif step == "webhook":
                if webhook_url:
                    call = db.one("SELECT id, agent_id, revision, status, disposition, is_test FROM calls WHERE id=?", (call_id,))
                    enqueue_outbox(db, kind="webhook", call_id=call_id, case_id=None, target=webhook_url,
                                   key=f"webhook:call.completed:{call_id}", payload={"event": "call.completed", "call": call})
        except Exception as e:  # independent steps; the lease sweeper retries unfinished ones
            failed.append(step)
            db.x("UPDATE completion_jobs SET last_error=? WHERE call_id=?", (f"{step}: {type(e).__name__}: {e}"[:500], call_id))
            continue
        if not checkpoint(db, call_id, token, step):
            raise RuntimeError("completion lease lost")
    if not failed:
        checkpoint(db, call_id, token, "done")
    return failed


# ---------- outbox ----------

def enqueue_outbox(db: DB, *, kind: str, call_id: Optional[str], case_id: Optional[str], target: str, key: str,
                   payload: Dict[str, Any], max_attempts: int = MAX_ATTEMPTS) -> Optional[str]:
    oid = f"obx_{uuid.uuid4().hex[:12]}"
    t = now()
    n = db.x("INSERT OR IGNORE INTO outbox(id, kind, call_id, case_id, target, idempotency_key, payload, status, max_attempts,"
             " next_attempt_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
             (oid, kind, call_id, case_id, target, key, json.dumps(payload, ensure_ascii=False), "pending", max_attempts, t, t, t))
    return oid if n == 1 else None


def claim_outbox(db: DB, lease_s: float = LEASE_S) -> Optional[Dict[str, Any]]:
    token = uuid.uuid4().hex
    t = now()
    with db.tx() as c:
        row = c.execute("SELECT * FROM outbox WHERE (status='pending' AND next_attempt_at <= ?) OR (status='sending' AND lease_until < ?)"
                        " ORDER BY next_attempt_at LIMIT 1", (t, t)).fetchone()
        if not row:
            return None
        c.execute("UPDATE outbox SET status='sending', lease_token=?, lease_until=?, updated_at=? WHERE id=?", (token, t + lease_s, t, row["id"]))
    item = dict(row)
    item["lease_token"] = token
    return item


def _backoff(attempts: int) -> float:
    return min(MAX_DELAY_S, BASE_DELAY_S * (2 ** max(0, attempts - 1)))


def finish_outbox(db: DB, item: Dict[str, Any], outcome: str, *, error: str = "", receipt: Optional[Dict[str, Any]] = None) -> str:
    """outcome: sent | retry | dead. Returns the new status."""
    attempts = item["attempts"] + 1
    if outcome == "retry" and attempts >= item["max_attempts"]:
        outcome = "dead"
    status = {"sent": "sent", "retry": "pending", "dead": "dead"}[outcome]
    with db.tx() as c:
        cur = c.execute("SELECT lease_token FROM outbox WHERE id=?", (item["id"],)).fetchone()
        if not cur or cur["lease_token"] != item["lease_token"]:
            return "lease_lost"
        c.execute("UPDATE outbox SET status=?, attempts=?, next_attempt_at=?, last_error=?, lease_token=NULL, updated_at=? WHERE id=?",
                  (status, attempts, now() + (_backoff(attempts) if status == "pending" else 0), error[:500], now(), item["id"]))
        if receipt is not None:
            c.execute("INSERT INTO receipts(call_id, outbox_id, action, idempotency_key, outcome, sandbox, external_reference, detail, at)"
                      " VALUES (?,?,?,?,?,?,?,?,?)",
                      (item["call_id"], item["id"], item["kind"], item["idempotency_key"], receipt["outcome"], 1 if receipt.get("sandbox") else 0,
                       receipt.get("external_reference"), json.dumps(redact(receipt.get("detail") or {}), ensure_ascii=False), now()))
    return status


def deliver(db: DB, item: Dict[str, Any], sandbox_dir: Optional[str] = None, http: Optional[httpx.Client] = None) -> str:
    payload = j(item["payload"], {})
    if item["kind"] == "case_delivery":
        case = db.one("SELECT * FROM cases WHERE id=?", (item["case_id"],))
        if not case:
            return finish_outbox(db, item, "dead", error="case missing")
        if os.environ.get("STUDIO_DELIVERY_LIVE") == "1":
            # No live channel adapter exists in this repo (owner decision W5). Refuse, never pretend.
            return finish_outbox(db, item, "dead", error="live delivery requested but no live channel adapter is configured",
                                 receipt={"outcome": "refused", "sandbox": False, "detail": {"reason": "no live adapter"}})
        d = Path(sandbox_dir or os.environ.get("STUDIO_SANDBOX_DIR", "data/sandbox_outbox"))
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{case['id']}.json").write_text(json.dumps({
            "sandbox": True, "note": "TEST DELIVERY. Not sent to any office. No office reference exists.",
            "case_id": case["id"], "channel_id": case["channel_id"], "petition": case["petition"],
            "slots": redact(j(case["slots"], {})), "idempotency_key": item["idempotency_key"],
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        st = finish_outbox(db, item, "sent", receipt={"outcome": "written_to_sandbox", "sandbox": True, "external_reference": None,
                                                      "detail": {"path": f"sandbox_outbox/{case['id']}.json"}})
        if st == "sent":
            try:
                transition(db, case["id"], "SENT", actor="postcall", reason="sandbox delivery (test only, no office received it)",
                           evidence={"outbox_id": item["id"], "sandbox": True})
            except TransitionError:
                pass
        return st
    if item["kind"] == "webhook":
        secret = os.environ.get("STUDIO_WEBHOOK_SECRET", "")
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
        headers = {"Content-Type": "application/json", "Idempotency-Key": item["idempotency_key"]}
        if secret:
            headers["X-Studio-Signature"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        client = http or httpx.Client(timeout=10.0)
        try:
            r = client.post(item["target"], content=body, headers=headers)
        except httpx.HTTPError as e:
            return finish_outbox(db, item, "retry", error=f"{type(e).__name__}")
        if 200 <= r.status_code < 300:
            return finish_outbox(db, item, "sent", receipt={"outcome": f"http_{r.status_code}", "sandbox": False, "detail": {"status": r.status_code}})
        if r.status_code in RETRYABLE_STATUS:
            return finish_outbox(db, item, "retry", error=f"http {r.status_code}")
        return finish_outbox(db, item, "dead", error=f"http {r.status_code} (permanent)",
                             receipt={"outcome": f"http_{r.status_code}", "sandbox": False, "detail": {"status": r.status_code}})
    return finish_outbox(db, item, "dead", error=f"unknown kind {item['kind']}")


def retry_dead(db: DB, outbox_id: str) -> bool:
    return db.x("UPDATE outbox SET status='pending', attempts=0, next_attempt_at=?, updated_at=? WHERE id=? AND status='dead'",
                (now(), now(), outbox_id)) == 1
