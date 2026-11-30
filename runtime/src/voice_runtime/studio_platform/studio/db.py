"""SQLite storage for the studio (WAL; one file on the `data` volume).

The connection opens on first use, never at import, so importing the API creates no files. Postgres is the
staging and production target (the plan is in the Layer 4 notebook file): every query here is plain SQL with
`?` parameters and no SQLite-only features beyond `INSERT OR IGNORE`, to keep that port small.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT, architecture TEXT NOT NULL,
  published_revision INTEGER, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS agent_versions (
  agent_id TEXT NOT NULL, revision INTEGER NOT NULL, config TEXT NOT NULL, note TEXT,
  created_by TEXT, created_at REAL NOT NULL, published_at REAL, gate TEXT, pins TEXT,
  PRIMARY KEY (agent_id, revision));
CREATE TABLE IF NOT EXISTS calls (
  id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, revision INTEGER NOT NULL, snapshot TEXT NOT NULL,
  room TEXT NOT NULL, is_test INTEGER NOT NULL DEFAULT 1, channel TEXT NOT NULL DEFAULT 'web',
  status TEXT NOT NULL DEFAULT 'created', disposition TEXT, end_reason TEXT,
  created_at REAL NOT NULL, started_at REAL, ended_at REAL, providers TEXT, created_by TEXT, pins TEXT);
CREATE TABLE IF NOT EXISTS call_events (
  call_id TEXT NOT NULL, seq INTEGER NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY (call_id, seq));
CREATE TABLE IF NOT EXISTS turns (
  call_id TEXT NOT NULL, n INTEGER NOT NULL, user_text TEXT, user_confidence REAL, agent_text TEXT,
  interrupted INTEGER NOT NULL DEFAULT 0, metrics TEXT, decision TEXT, at REAL NOT NULL,
  PRIMARY KEY (call_id, n));
CREATE TABLE IF NOT EXISTS cases (
  id TEXT PRIMARY KEY, call_id TEXT, agent_id TEXT, status TEXT NOT NULL, slots TEXT, petition TEXT,
  channel_id TEXT, sandbox INTEGER NOT NULL DEFAULT 1, office_reference TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS case_transitions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, from_status TEXT, to_status TEXT NOT NULL,
  actor TEXT NOT NULL, reason TEXT, evidence TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS completion_jobs (
  call_id TEXT PRIMARY KEY, status TEXT NOT NULL, steps TEXT NOT NULL DEFAULT '[]',
  lease_token TEXT, lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, call_id TEXT, case_id TEXT, target TEXT,
  idempotency_key TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, status TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 5,
  next_attempt_at REAL NOT NULL, lease_token TEXT, lease_until REAL, last_error TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS receipts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, call_id TEXT, outbox_id TEXT, action TEXT NOT NULL,
  idempotency_key TEXT, outcome TEXT NOT NULL, sandbox INTEGER NOT NULL, external_reference TEXT,
  detail TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS qa_reviews (
  call_id TEXT PRIMARY KEY, sampled INTEGER NOT NULL, auto_tags TEXT NOT NULL, human_tags TEXT,
  note TEXT, reviewer TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS flags (
  id INTEGER PRIMARY KEY AUTOINCREMENT, call_id TEXT NOT NULL, turn INTEGER, note TEXT, actor TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS eval_runs (
  id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, revision INTEGER NOT NULL, suite TEXT NOT NULL,
  repeat INTEGER NOT NULL, status TEXT NOT NULL, pass_rate REAL, report TEXT, created_by TEXT,
  created_at REAL NOT NULL, finished_at REAL, pins TEXT);
CREATE TABLE IF NOT EXISTS replays (
  id TEXT PRIMARY KEY, call_id TEXT NOT NULL, agent_id TEXT NOT NULL, revision INTEGER NOT NULL,
  report TEXT NOT NULL, created_by TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, role TEXT, action TEXT NOT NULL,
  target TEXT, detail TEXT, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_calls_created ON calls(created_at);
CREATE INDEX IF NOT EXISTS idx_turns_at ON turns(at);
CREATE INDEX IF NOT EXISTS idx_events_at ON call_events(at);
CREATE INDEX IF NOT EXISTS idx_outbox_due ON outbox(status, next_attempt_at);
"""


def now() -> float:
    return time.time()


class DB:
    def __init__(self, path: str | None = None, *, on_open: Callable[[DB], None] | None = None) -> None:
        self.path = path or os.environ.get("STUDIO_DB_PATH", "data/studio.db")
        self._lock = threading.RLock()
        self._on_open = on_open
        self._db: sqlite3.Connection | None = None

    @property
    def _conn(self) -> sqlite3.Connection:
        with self._lock:
            if self._db is None:
                if self.path != ":memory:":
                    os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
                conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=10)
                conn.row_factory = sqlite3.Row
                if self.path != ":memory:":
                    conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA foreign_keys=ON")
                conn.executescript(SCHEMA)
                self._db = conn
                if self._on_open:
                    self._on_open(self)
            return self._db

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def q(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    def one(self, sql: str, args: tuple = ()) -> dict[str, Any] | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql: str, args: tuple = ()) -> int:
        with self._lock:
            return self._conn.execute(sql, args).rowcount

    def audit(self, actor: str, role: str | None, action: str, target: str = "", detail: Any = None) -> None:
        self.x("INSERT INTO audit(actor, role, action, target, detail, at) VALUES (?,?,?,?,?,?)",
               (actor, role, action, target, json.dumps(detail or {}, ensure_ascii=False), now()))


def j(v: str | None, default: Any = None) -> Any:
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default
