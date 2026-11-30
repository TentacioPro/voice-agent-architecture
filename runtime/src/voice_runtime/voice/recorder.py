"""Turn recorder: subscribes to AgentSession events and posts them to the studio API.

Everything that leaves the worker passes the PII firewall first (phone numbers, Aadhaar-like
digit runs, emails). Events go to `/internal/calls/{id}/events` with the worker's service token.
If the API is unreachable, events stay in a bounded in-memory queue and are retried; the call
itself never blocks on the recorder.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import deque
from typing import Any

import httpx

from voice_runtime.workflow.civic.core.privacy_firewall import PrivacyFirewall
from voice_runtime.workflow.civic.session import default_locale

log = logging.getLogger("recorder")
_firewall = PrivacyFirewall(default_locale())  # the locale's number words, so spoken Aadhaar is caught


def scrub(text: str | None) -> str:
    """PII-scrub text, keeping line breaks: the firewall collapses whitespace, which flattened stored petitions."""
    if not text:
        return ""
    if "\n" not in text:
        return _firewall.scrub(text).redacted_text
    return "\n".join(_firewall.scrub(line).redacted_text if line.strip() else "" for line in text.split("\n"))


def _scrub_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, dict):
        return {k: _scrub_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub_obj(v) for v in obj]
    return obj


class Recorder:
    def __init__(self, call_id: str, api_url: str | None = None, token: str | None = None) -> None:
        self.call_id = call_id
        self.api_url = (api_url or os.environ.get("STUDIO_API_URL", "http://api:8000")).rstrip("/")
        self.token = token or os.environ.get("STUDIO_SERVICE_TOKEN", "")
        self._q: deque[dict[str, Any]] = deque(maxlen=2000)
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._client = httpx.AsyncClient(timeout=5.0)
        self.seq = 0

    def start(self) -> None:
        self._task = asyncio.create_task(self._pump())

    def emit(self, event: str, data: dict[str, Any] | None = None, **fields: Any) -> None:
        """`event` is the event type; payload goes in `data` (or as keywords). Payloads may contain a "kind" key."""
        self.seq += 1
        payload = {**(data or {}), **fields}
        self._q.append({"seq": self.seq, "kind": event, "at": time.time(), "data": _scrub_obj(payload)})
        self._wake.set()

    async def _pump(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            await self.flush()

    async def flush(self) -> bool:
        while self._q:
            batch = list(self._q)[:50]
            try:
                r = await self._client.post(
                    f"{self.api_url}/internal/calls/{self.call_id}/events",
                    json={"events": batch},
                    headers={"Authorization": f"Bearer {self.token}"},
                )
                r.raise_for_status()
            except Exception as e:  # keep the call alive; retry later
                log.warning("recorder post failed (%s), %d events queued", type(e).__name__, len(self._q))
                await asyncio.sleep(1.0)
                return False
            for _ in batch:  # a concurrent flush may already have taken some of this batch
                if self._q:
                    self._q.popleft()
        return True

    async def aclose(self) -> None:
        for _ in range(5):
            if await self.flush():
                break
        if self._task:
            self._task.cancel()
        await self._client.aclose()


def attach(session, rec: Recorder) -> None:
    """Wire LiveKit session events to the recorder."""

    @session.on("user_input_transcribed")
    def _tr(ev):
        if ev.is_final:
            rec.emit("user_final", text=ev.transcript, language=getattr(ev, "language", None))

    @session.on("conversation_item_added")
    def _item(ev):
        item = ev.item
        if getattr(item, "type", None) != "message":
            return
        m = dict(item.metrics or {})
        rec.emit(
            "message",
            role=item.role,
            text=item.text_content or "",
            interrupted=bool(item.interrupted),
            confidence=item.transcript_confidence,
            metrics={k: v for k, v in m.items() if isinstance(v, (int, float))},
        )

    @session.on("agent_false_interruption")
    def _fi(ev):
        rec.emit("false_interruption", resumed=bool(ev.resumed))

    @session.on("agent_state_changed")
    def _as(ev):
        rec.emit("agent_state", old=ev.old_state, new=ev.new_state)

    @session.on("user_state_changed")
    def _us(ev):
        rec.emit("user_state", old=ev.old_state, new=ev.new_state)

    @session.on("error")
    def _err(ev):
        rec.emit("error", source=type(ev.source).__name__, error=type(ev.error).__name__,
                 recoverable=bool(getattr(ev.error, "recoverable", False)))

    @session.on("close")
    def _close(ev):
        rec.emit("closed", reason=str(ev.reason), error=type(ev.error).__name__ if ev.error else None)
