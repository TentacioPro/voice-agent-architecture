"""The reviewer queue: stored Layer 3 drafts with their call, turn trace, revision, and versions (D029, D045).

Drafts are read through the Layer 3 draft store's public API (`get`, `dump_rows`) from `STUDIO_DRAFT_DB_PATH`.
Everything the queue returns passes `redact` first: any 4-4-4 digit group is treated as an Aadhaar number
(stricter than Layer 3, which needs context words), and secrets are removed by value and by shape.
"""

from __future__ import annotations

import os
import re
from typing import Any

from voice_runtime.workflow.civic.core.privacy_firewall import AADHAAR_MARK
from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore

SECRET_MARK = "[REDACTED_SECRET]"
_AADHAAR = re.compile(r"(?<![\w])\d{4}[\s-]?\d{4}[\s-]?\d{4}(?![\w])")
_BEARER = re.compile(r"(?i)\bbearer\s+\S+")
_KEYLIKE = re.compile(r"\b(?:sk|pk|rk|nks|lk|api|key|tok|svc)[_-][A-Za-z0-9_-]{16,}")
_SECRET_ENV = re.compile(r"(?i)(SECRET|TOKEN|API_KEY|PASSWORD)")


def _secret_values() -> list[str]:
    vals = [v for k, v in os.environ.items() if _SECRET_ENV.search(k) and len(v) >= 12]
    return sorted(set(vals), key=len, reverse=True)


def redact_text(text: str, secrets: list[str]) -> str:
    for s in secrets:
        text = text.replace(s, SECRET_MARK)
    text = _BEARER.sub(SECRET_MARK, text)
    text = _KEYLIKE.sub(SECRET_MARK, text)
    return _AADHAAR.sub(AADHAAR_MARK, text)


def redact(value: Any, secrets: list[str] | None = None) -> Any:
    secrets = _secret_values() if secrets is None else secrets
    if isinstance(value, str):
        return redact_text(value, secrets)
    if isinstance(value, dict):
        return {k: redact(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, secrets) for v in value]
    return value


def draft_store() -> SQLiteDraftStore | None:
    path = os.environ.get("STUDIO_DRAFT_DB_PATH", "").strip()
    return SQLiteDraftStore(path) if path and os.path.exists(path) else None


def draft_summary(store: SQLiteDraftStore, call_id: str) -> dict[str, Any] | None:
    rec = store.get(call_id)
    if rec is None:
        return None
    # The draft ID is left out: reviewers work by call ID, and a 12-digit hex ID could read as an Aadhaar number.
    return {"call_id": rec.call_id, "revision": rec.revision, "sealed": rec.sealed,
            "state": rec.lifecycle.state, "outcome": rec.lifecycle.outcome,
            "versions": rec.payload.get("versions", {}), "payload": rec.payload}


def list_drafts(store: SQLiteDraftStore, limit: int = 200) -> list[dict[str, Any]]:
    call_ids = [r["call_id"] for r in store.dump_rows()["drafts"]][-limit:]
    return [d for d in (draft_summary(store, c) for c in reversed(call_ids)) if d]
