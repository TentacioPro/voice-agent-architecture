"""Studio API: agents, versions, publish gate, calls, turns, evals, overview, post-call, reviewer queue.

Run: uvicorn voice_runtime.studio_platform.studio.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import statistics
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from voice_runtime.studio_platform import pins as pinning
from voice_runtime.studio_platform.evals import suite_format
from voice_runtime.studio_platform.release import ReleaseRefused, check_releasable, current_release, stage
from voice_runtime.studio_platform.studio import publishing, review
from voice_runtime.studio_platform.studio.auth import Principal, require, service
from voice_runtime.studio_platform.studio.cases import create_sealed_case
from voice_runtime.studio_platform.studio.clientip import client_key
from voice_runtime.studio_platform.studio.db import DB, j, now
from voice_runtime.studio_platform.studio.grants import caller_grants
from voice_runtime.studio_platform.studio.ratelimit import RateLimiter
from voice_runtime.studio_platform.studio.retention import load_policy, purge
from voice_runtime.studio_platform.studio.seed import SEED_AGENTS
from voice_runtime.workflow.postcall.engine import QA_TAGS, enqueue_completion, retry_dead

ROOT = Path(__file__).resolve().parents[4]  # runtime/
PACKAGE = Path(__file__).resolve().parents[2]  # src/voice_runtime/
STUDIO_DIR = ROOT / "studio"
ARCHS = {"civic_flow", "rag_llm"}

# Roles (D029): Creator drafts and tests, Publisher publishes, Reviewer reviews drafts, Operations rolls back.
CREATOR, PUBLISHER, REVIEWER, OPERATIONS = "creator", "publisher", "reviewer", "operations"
ANYONE: tuple[str, ...] = ()

db = DB(on_open=lambda d: seed(d))
app = FastAPI(title="NammaKural Studio API", version="6.0.0", docs_url="/v1/docs", openapi_url="/v1/openapi.json")

public_call_limiter = RateLimiter(int(os.environ.get("PUBLIC_CALLS_PER_10MIN", "5")), 600,
                                  max_keys=int(os.environ.get("STUDIO_RATE_LIMIT_MAX_KEYS", "10000")))
public_case_limiter = RateLimiter(int(os.environ.get("PUBLIC_CASE_READS_PER_MIN", "30")), 60,
                                  max_keys=int(os.environ.get("STUDIO_RATE_LIMIT_MAX_KEYS", "10000")))


@app.exception_handler(HTTPException)
async def _http_err(_: Request, exc: HTTPException):
    d = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content={"error": d})


def err(status: int, code: str, msg: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": msg})


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    return resp


def seed(d: DB) -> None:
    """Revision 1 of each built-in agent, on first open of a database (never at import)."""
    for a in SEED_AGENTS:
        if d.one("SELECT 1 FROM agents WHERE id=?", (a["id"],)):
            continue
        t = now()
        d.x("INSERT INTO agents(id, name, description, architecture, created_at) VALUES (?,?,?,?,?)",
            (a["id"], a["name"], a["description"], a["config"]["architecture"], t))
        pins = pinning.compute_pins(a["id"], 1, a["config"], current_release())
        d.x("INSERT INTO agent_versions(agent_id, revision, config, note, created_by, created_at, pins) VALUES (?,?,?,?,?,?,?)",
            (a["id"], 1, json.dumps(a["config"], ensure_ascii=False), "seed revision", "seed", t, json.dumps(pins)))


def release_ready() -> tuple[bool, str]:
    try:
        check_releasable(stage(), current_release())
    except ReleaseRefused as e:
        return False, str(e)
    return True, ""


def require_release() -> None:
    ok, why = release_ready()
    if not ok:
        raise err(503, "release_refused", why)


# ---------------- health ----------------

@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/readyz")
def readyz():
    from voice_runtime.studio_platform.studio.auth import load_tokens

    checks = {
        "db": bool(db.one("SELECT 1 AS ok")),
        "operator_auth_configured": bool(load_tokens()),
        "service_token_configured": len(os.environ.get("STUDIO_SERVICE_TOKEN", "")) >= 32,
        "livekit_configured": bool(os.environ.get("LIVEKIT_API_KEY") and os.environ.get("LIVEKIT_API_SECRET")),
        "release_committed": release_ready()[0],
    }
    ok = all(checks.values())
    return JSONResponse(status_code=200 if ok else 503,
                        content={"ready": ok, "stage": stage(), "release": current_release(), "checks": checks})


@app.get("/v1/me")
def me(p: Principal = Depends(require())):
    return {"subject": p.subject, "roles": list(p.roles), "token_id": p.token_id}


@app.get("/v1/release")
def release(p: Principal = Depends(require())):
    return {"release": current_release(), "stage": stage()}


# ---------------- agents & versions ----------------

def agent_row(agent_id: str) -> dict[str, Any]:
    a = db.one("SELECT * FROM agents WHERE id=?", (agent_id,))
    if not a:
        raise err(404, "not_found", f"no agent {agent_id}")
    return a


def version(agent_id: str, rev: int | None) -> dict[str, Any]:
    if rev is None:
        v = db.one("SELECT * FROM agent_versions WHERE agent_id=? ORDER BY revision DESC LIMIT 1", (agent_id,))
    else:
        v = db.one("SELECT * FROM agent_versions WHERE agent_id=? AND revision=?", (agent_id, rev))
    if not v:
        raise err(404, "not_found", f"no revision {rev} for {agent_id}")
    v["config"] = j(v["config"], {})
    v["gate"] = j(v["gate"], None)
    v["pins"] = j(v["pins"], None)
    return v


@app.get("/v1/agents")
def list_agents(p: Principal = Depends(require())):
    items = []
    for a in db.q("SELECT * FROM agents ORDER BY created_at"):
        latest = db.one("SELECT MAX(revision) r FROM agent_versions WHERE agent_id=?", (a["id"],))["r"]
        calls = db.one("SELECT COUNT(*) n, MAX(created_at) last FROM calls WHERE agent_id=?", (a["id"],))
        last_eval = db.one("SELECT suite, pass_rate, revision, finished_at FROM eval_runs WHERE agent_id=? AND status='done' ORDER BY finished_at DESC LIMIT 1", (a["id"],))
        items.append({**a, "latest_revision": latest, "calls": calls["n"], "last_call_at": calls["last"], "last_eval": last_eval})
    return {"items": items, "next_cursor": None}


@app.get("/v1/agents/{agent_id}")
def get_agent(agent_id: str, p: Principal = Depends(require())):
    a = agent_row(agent_id)
    versions = db.q("SELECT revision, note, created_by, created_at, published_at, gate FROM agent_versions WHERE agent_id=? ORDER BY revision DESC", (agent_id,))
    for v in versions:
        v["gate"] = j(v["gate"], None)
    return {**a, "versions": versions, "draft": version(agent_id, None),
            "editors": sorted(publishing.editors(db, agent_id, versions[0]["revision"])) if versions else []}


@app.get("/v1/agents/{agent_id}/versions/{rev}")
def get_version(agent_id: str, rev: int, p: Principal = Depends(require())):
    return version(agent_id, rev)


class NewVersion(BaseModel):
    config: dict[str, Any]
    note: str = ""


def validate_config(cfg: dict[str, Any]) -> list[str]:
    problems = []
    if cfg.get("architecture") not in ARCHS:
        problems.append(f"architecture must be one of {sorted(ARCHS)}")
    t = cfg.get("turn", {})
    if t.get("detection", "stt") not in ("stt", "vad", "multilingual"):
        problems.append("turn.detection must be stt | vad | multilingual")
    if t.get("detection") == "multilingual" and str(cfg.get("language", "")).startswith("ta"):
        problems.append("LiveKit's multilingual turn detector (v0.4.1-intl) has no Tamil; use stt endpointing for ta-IN")
    if t.get("detection") == "multilingual":
        problems.append("the turn-detector plugin is not installed in this image (model not bundled); use stt or vad")
    ep = t.get("endpointing", {})
    if ep and not (0 < float(ep.get("min_delay", 0.5)) <= float(ep.get("max_delay", 3.0)) <= 10):
        problems.append("turn.endpointing needs 0 < min_delay <= max_delay <= 10")
    it = t.get("interruption", {})
    if it and not (0 <= float(it.get("min_duration", 0.5)) <= 3):
        problems.append("turn.interruption.min_duration must be within 0..3 s")
    problems += publishing.suite_problems(cfg.get("eval_suites") or [])
    if cfg.get("architecture") == "civic_flow" and cfg.get("turn", {}).get("preemptive_generation"):
        problems.append("civic_flow mutates case state per turn; preemptive generation would apply a turn twice")
    problems += pinning.pack_problems(cfg.get("packs") or {}, stage())
    return problems


@app.post("/v1/agents/{agent_id}/versions")
def new_version(agent_id: str, body: NewVersion, p: Principal = Depends(require(CREATOR))):
    a = agent_row(agent_id)
    if body.config.get("architecture") != a["architecture"]:
        raise err(422, "invalid_config", "architecture cannot change between revisions; create a new agent")
    problems = validate_config(body.config)
    if problems:
        raise err(422, "invalid_config", "; ".join(problems))
    with db.tx() as c:
        rev = c.execute("SELECT MAX(revision) r FROM agent_versions WHERE agent_id=?", (agent_id,)).fetchone()["r"] + 1
        pins = pinning.compute_pins(agent_id, rev, body.config, current_release())
        c.execute("INSERT INTO agent_versions(agent_id, revision, config, note, created_by, created_at, pins) VALUES (?,?,?,?,?,?,?)",
                  (agent_id, rev, json.dumps(body.config, ensure_ascii=False), body.note, p.subject, now(), json.dumps(pins)))
    db.audit(p.subject, p.role, "version.create", f"{agent_id}@{rev}",
             {"note": body.note, "definition_sha256": pins["definition"]["sha256"]})
    return version(agent_id, rev)


def _flatten(d: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flatten(v, f"{prefix}{k}."))
    else:
        out[prefix[:-1]] = d
    return out


@app.get("/v1/agents/{agent_id}/diff")
def diff(agent_id: str, a: int, b: int, p: Principal = Depends(require())):
    fa, fb = _flatten(version(agent_id, a)["config"]), _flatten(version(agent_id, b)["config"])
    keys = sorted(set(fa) | set(fb))
    return {"a": a, "b": b, "changes": [{"key": k, "a": fa.get(k), "b": fb.get(k)} for k in keys if fa.get(k) != fb.get(k)]}


def gate_for(agent_id: str, rev: int) -> dict[str, Any]:
    v = version(agent_id, rev)
    cfg = v["config"]
    checks = []
    for suite in cfg.get("eval_suites", []):
        run = db.one("SELECT id, report, pins FROM eval_runs WHERE agent_id=? AND revision=? AND suite=? AND status='done'"
                     " ORDER BY finished_at DESC LIMIT 1", (agent_id, rev, suite))
        if not run:
            checks.append({"suite": suite, "ok": False, "reason": "no finished eval run for this revision"})
        elif j(run["pins"], None) != v["pins"]:
            checks.append({"suite": suite, "ok": False, "run_id": run["id"], "reason": "the run was not made against this version's pins"})
        else:
            checks.append({"run_id": run["id"], **publishing.judge_suite(suite, j(run["report"], {}))})
    problems = validate_config(cfg) + publishing.stage_pin_problems(v["pins"], stage())
    return {"ok": bool(checks) and all(c["ok"] for c in checks) and not problems, "checks": checks,
            "config_problems": problems, "pins": v["pins"]}


@app.get("/v1/agents/{agent_id}/gate/{rev}")
def get_gate(agent_id: str, rev: int, p: Principal = Depends(require())):
    return gate_for(agent_id, rev)


class Publish(BaseModel):
    revision: int


@app.post("/v1/agents/{agent_id}/publish")
def publish(agent_id: str, body: Publish, p: Principal = Depends(require(PUBLISHER))):
    agent_row(agent_id)
    version(agent_id, body.revision)
    editors = publishing.editors(db, agent_id, body.revision)
    if p.subject in editors:
        db.audit(p.subject, p.role, "publish.refused", f"{agent_id}@{body.revision}", {"reason": "publisher_edited"})
        raise err(403, "publisher_edited",
                  f"{p.subject} authored a revision since the last published version; another Publisher must publish it")
    require_release()
    g = gate_for(agent_id, body.revision)
    if not g["ok"]:
        db.audit(p.subject, p.role, "publish.blocked", f"{agent_id}@{body.revision}", g)
        raise err(409, "gate_failed", json.dumps(g, ensure_ascii=False))
    with db.tx() as c:
        c.execute("UPDATE agent_versions SET published_at=?, gate=? WHERE agent_id=? AND revision=?",
                  (now(), json.dumps(g), agent_id, body.revision))
        c.execute("UPDATE agents SET published_revision=? WHERE id=?", (body.revision, agent_id))
    db.audit(p.subject, p.role, "publish", f"{agent_id}@{body.revision}", {"gate": g, "editors": sorted(editors)})
    return {"agent_id": agent_id, "published_revision": body.revision, "gate": g}


class Rollback(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    revision: int | None = None  # None: the last known-good approved version before the current one


@app.post("/v1/agents/{agent_id}/rollback")
def rollback(agent_id: str, body: Rollback, p: Principal = Depends(require(OPERATIONS))):
    """The only emergency lever (D029): new calls go back to an approved version; live calls keep their pins."""
    if not body.reason.strip():
        raise err(422, "reason_required", "say why you are rolling back")
    current = agent_row(agent_id)["published_revision"]
    target = body.revision if body.revision is not None else publishing.last_known_good(db, agent_id, current)
    if target is None:
        raise err(409, "no_known_good", "no earlier approved version to roll back to")
    to = version(agent_id, target)
    if not to["published_at"]:
        raise err(409, "never_published", "only a revision that once passed the gate can be rolled back to")
    frm = version(agent_id, current) if current else None
    db.x("UPDATE agents SET published_revision=? WHERE id=?", (target, agent_id))
    db.audit(p.subject, p.role, "rollback", f"{agent_id}@{target}",
             {"reason": body.reason.strip(), "from_revision": current, "to_revision": target,
              "from_pins": frm["pins"] if frm else None, "to_pins": to["pins"]})
    return {"agent_id": agent_id, "published_revision": target, "from_revision": current}


# ---------------- calls (session tokens are minted here, never by the client) ----------------

_DIGIT_RUN = re.compile(r"\d{12}")


def new_id(prefix: str) -> str:
    """A random ID with no 12-digit run, so the reviewer redaction never mistakes it for an Aadhaar number."""
    while True:
        h = uuid.uuid4().hex[:16]
        if not _DIGIT_RUN.search(h):
            return f"{prefix}_{h}"


class NewCall(BaseModel):
    agent_id: str
    revision: int | None = None  # None = published revision (or latest draft for a test call)
    test: bool = True


def _mint(call_id: str, room: str, identity: str) -> dict[str, Any]:
    """A caller token on the configured LiveKit server: microphone audio plus data, nothing else."""
    from livekit import api as lk

    key, secret = os.environ.get("LIVEKIT_API_KEY", ""), os.environ.get("LIVEKIT_API_SECRET", "")
    if not key or len(secret) < 32:
        raise err(503, "livekit_not_configured", "LIVEKIT_API_KEY / LIVEKIT_API_SECRET (32+ chars) not set")
    tok = (lk.AccessToken(key, secret).with_identity(identity).with_name("caller")
           .with_grants(caller_grants(room))
           .with_room_config(lk.RoomConfiguration(agents=[lk.RoomAgentDispatch(
               agent_name=os.environ.get("STUDIO_AGENT_NAME", "studio-runtime"), metadata=json.dumps({"call_id": call_id}))]))
           .with_ttl(timedelta(minutes=int(os.environ.get("CALL_TOKEN_TTL_MIN", "10")))))
    return {"token": tok.to_jwt(), "livekit_url": os.environ.get("LIVEKIT_PUBLIC_URL", "ws://localhost:7880")}


def _create_call(agent_id: str, rev: int | None, test: bool, actor: str, channel: str) -> dict[str, Any]:
    """Freeze the version's config and pins on the call row: nothing published later reaches this call."""
    require_release()
    a = agent_row(agent_id)
    if rev is None:
        rev = a["published_revision"] if not test else None
        if rev is None and not test:
            raise err(409, "not_published", "agent has no published revision")
    v = version(agent_id, rev)
    call_id, room = new_id("call"), new_id("room")
    db.x("INSERT INTO calls(id, agent_id, revision, snapshot, room, is_test, channel, status, created_at, created_by, pins)"
         " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
         (call_id, agent_id, v["revision"], json.dumps(v["config"], ensure_ascii=False), room, 1 if test else 0, channel,
          "created", now(), actor, json.dumps(v["pins"])))
    creds = _mint(call_id, room, f"caller_{uuid.uuid4().hex[:8]}")
    return {"call_id": call_id, "room": room, "revision": v["revision"], **creds}


@app.post("/v1/calls")
def new_call(body: NewCall, p: Principal = Depends(require(CREATOR))):
    out = _create_call(body.agent_id, body.revision, body.test, p.subject, "studio_web")
    db.audit(p.subject, p.role, "call.create", out["call_id"], {"agent": body.agent_id, "revision": out["revision"]})
    return out


@app.post("/v1/public/calls")
def public_call(body: NewCall, request: Request):
    allowed = {x.strip() for x in os.environ.get("STUDIO_PUBLIC_AGENTS", "").split(",") if x.strip()}
    if body.agent_id not in allowed:
        raise err(404, "not_found", "no public agent with that id")
    if not public_call_limiter.hit(client_key(request)):
        raise err(429, "rate_limited", "too many calls from this address; try again in a few minutes")
    return _create_call(body.agent_id, None, False, "public", "public_web")


def _call_out(c: dict[str, Any]) -> dict[str, Any]:
    turns = db.q("SELECT metrics FROM turns WHERE call_id=?", (c["id"],))
    e2e = [j(t["metrics"], {}).get("e2e_latency") for t in turns]
    e2e = [x for x in e2e if isinstance(x, (int, float))]
    qa = db.one("SELECT sampled, auto_tags, human_tags FROM qa_reviews WHERE call_id=?", (c["id"],))
    dur = (c["ended_at"] or (time.time() if c["status"] == "live" else c["started_at"] or c["created_at"])) - (c["started_at"] or c["created_at"])
    return {
        "id": c["id"], "agent_id": c["agent_id"], "revision": c["revision"], "channel": c["channel"],
        "status": c["status"], "disposition": c["disposition"], "end_reason": c["end_reason"],
        "is_test": bool(c["is_test"]), "created_at": c["created_at"], "started_at": c["started_at"], "ended_at": c["ended_at"],
        "duration_s": round(max(0.0, dur), 1),
        "turns": db.one("SELECT COUNT(*) n FROM turns WHERE call_id=? AND user_text IS NOT NULL", (c["id"],))["n"],
        "latency_p50_ms": round(statistics.median(e2e) * 1000) if e2e else None,
        "flags": j(qa["auto_tags"], []) if qa else [],
        "qa_sampled": bool(qa["sampled"]) if qa else None,
        "release": (j(c["pins"], {}) or {}).get("release"),
    }


@app.get("/v1/calls")
def list_calls(status: str = "all", agent: str | None = None, limit: int = 50, p: Principal = Depends(require())):
    sql, args = "SELECT * FROM calls WHERE 1=1", []
    if status == "live":
        sql += " AND status='live'"
    if agent:
        sql += " AND agent_id=?"
        args.append(agent)
    sql += " ORDER BY created_at DESC LIMIT ?"
    args.append(min(max(limit, 1), 200))
    return {"items": [_call_out(c) for c in db.q(sql, tuple(args))], "next_cursor": None}


def call_row(call_id: str) -> dict[str, Any]:
    c = db.one("SELECT * FROM calls WHERE id=?", (call_id,))
    if not c:
        raise err(404, "not_found", f"no call {call_id}")
    return c


@app.get("/v1/calls/{call_id}")
def get_call(call_id: str, p: Principal = Depends(require())):
    c = call_row(call_id)
    return {**_call_out(c), "snapshot": j(c["snapshot"], {}), "providers": j(c["providers"], None),
            "cases": db.q("SELECT id, status, channel_id, sandbox, office_reference FROM cases WHERE call_id=?", (call_id,)),
            "receipts": db.q("SELECT action, outcome, sandbox, external_reference, at FROM receipts WHERE call_id=?", (call_id,)),
            "completion": db.one("SELECT status, steps, attempts, last_error FROM completion_jobs WHERE call_id=?", (call_id,)),
            "qa": db.one("SELECT * FROM qa_reviews WHERE call_id=?", (call_id,)),
            "audio": {"available": False, "reason": "per-turn caller audio is not recorded in this build (no egress configured)"}}


@app.get("/v1/calls/{call_id}/turns")
def get_turns(call_id: str, p: Principal = Depends(require())):
    call_row(call_id)
    rows = db.q("SELECT * FROM turns WHERE call_id=? ORDER BY n", (call_id,))
    for r in rows:
        r["metrics"] = j(r["metrics"], {})
        r["decision"] = j(r["decision"], None)
        r["interrupted"] = bool(r["interrupted"])
    return {"items": rows, "next_cursor": None}


@app.get("/v1/calls/{call_id}/events")
def get_events(call_id: str, p: Principal = Depends(require())):
    call_row(call_id)
    return {"items": [{**e, "data": j(e["data"], {})} for e in db.q("SELECT * FROM call_events WHERE call_id=? ORDER BY seq", (call_id,))]}


class Flag(BaseModel):
    turn: int | None = None
    note: str = Field(default="", max_length=500)


@app.post("/v1/calls/{call_id}/flag")
def flag(call_id: str, body: Flag, p: Principal = Depends(require(REVIEWER))):
    call_row(call_id)
    db.x("INSERT INTO flags(call_id, turn, note, actor, at) VALUES (?,?,?,?,?)", (call_id, body.turn, body.note, p.subject, now()))
    return {"ok": True}


class QA(BaseModel):
    tags: list[str]
    note: str = Field(default="", max_length=1000)


@app.get("/v1/qa/tags")
def qa_tag_list(p: Principal = Depends(require())):
    return {"tags": QA_TAGS}


@app.post("/v1/calls/{call_id}/qa")
def qa(call_id: str, body: QA, p: Principal = Depends(require(REVIEWER))):
    call_row(call_id)
    bad = [t for t in body.tags if t not in QA_TAGS]
    if bad:
        raise err(422, "bad_tags", f"unknown tags {bad}; allowed {QA_TAGS}")
    db.x("INSERT INTO qa_reviews(call_id, sampled, auto_tags, at) VALUES (?,0,'[]',?) ON CONFLICT(call_id) DO NOTHING", (call_id, now()))
    db.x("UPDATE qa_reviews SET human_tags=?, note=?, reviewer=?, at=? WHERE call_id=?",
         (json.dumps(body.tags), body.note, p.subject, now(), call_id))
    return {"ok": True}


# ---------------- text test panel, replay ----------------

_text_sessions: dict[str, Any] = {}


async def _text_turn(cfg: dict[str, Any], key: str, text: str, action: str | None = None) -> dict[str, Any]:
    if cfg["architecture"] == "civic_flow":
        from voice_runtime.voice.agents.civic import CivicAgent
        from voice_runtime.workflow.civic.engine import CivicEngine

        ag = _text_sessions.get(key)
        if ag is None:
            ag = _text_sessions[key] = CivicAgent(call_id=key, config=cfg, engine=CivicEngine())
        t0 = time.perf_counter()
        if action == "consent":
            d = await ag.screen_consent()
        elif action == "confirm":
            d = await ag.screen_confirm()
        else:
            d = await ag.handle_text(text)
        return {"reply": d.get("tts_text", ""), "decision": {k: d.get(k) for k in ("kind", "source", "case_status", "confirmation_count", "missing_slots", "call_ended", "safety_verdict") if k in d},
                "card": ag.card(), "ms": round((time.perf_counter() - t0) * 1000, 1)}
    if action:
        raise err(422, "unsupported_action", "screen actions exist only for civic_flow agents")
    if not os.environ.get("SARVAM_API_KEY"):
        raise err(503, "llm_unavailable", "SARVAM_API_KEY is not set on the API; the helpline agent's LLM cannot run")
    from voice_runtime.studio_platform.evals.runner import _run_helpline_llm

    t0 = time.perf_counter()
    reply, decision = await _run_helpline_llm(text, cfg)
    return {"reply": reply, "decision": decision, "ms": round((time.perf_counter() - t0) * 1000, 1)}


class TextTurn(BaseModel):
    text: str = Field(default="", max_length=500)
    action: str | None = Field(default=None, pattern="^(consent|confirm)$")
    session: str | None = None
    revision: int | None = None


@app.post("/v1/agents/{agent_id}/test-text")
async def test_text(agent_id: str, body: TextTurn, p: Principal = Depends(require(CREATOR))):
    v = version(agent_id, body.revision)
    if not body.action and not body.text.strip():
        raise err(422, "empty", "text or action required")
    sess = body.session or f"txt_{uuid.uuid4().hex[:10]}"
    out = await _text_turn(v["config"], f"{agent_id}@{v['revision']}:{sess}", body.text, body.action)
    return {"session": sess, "revision": v["revision"], **out}


class Replay(BaseModel):
    revision: int


@app.post("/v1/calls/{call_id}/replay")
async def replay(call_id: str, body: Replay, p: Principal = Depends(require(CREATOR))):
    """Prompt replay (Dograh pattern): feed a past call's caller turns to another revision, compare replies."""
    c = call_row(call_id)
    v = version(c["agent_id"], body.revision)
    key = f"replay_{uuid.uuid4().hex[:8]}"
    rows = []
    for t in db.q("SELECT n, user_text, agent_text FROM turns WHERE call_id=? AND user_text IS NOT NULL ORDER BY n", (call_id,)):
        out = await _text_turn(v["config"], key, t["user_text"])
        rows.append({"n": t["n"], "caller": t["user_text"], "original": t["agent_text"], "replayed": out["reply"],
                     "same": (t["agent_text"] or "").strip() == (out["reply"] or "").strip()})
    rid = f"rpl_{uuid.uuid4().hex[:10]}"
    rep = {"call_id": call_id, "from_revision": c["revision"], "to_revision": body.revision, "turns": rows,
           "changed": sum(1 for r in rows if not r["same"])}
    db.x("INSERT INTO replays(id, call_id, agent_id, revision, report, created_by, at) VALUES (?,?,?,?,?,?,?)",
         (rid, call_id, c["agent_id"], body.revision, json.dumps(rep, ensure_ascii=False), p.subject, now()))
    return {"id": rid, **rep}


# ---------------- evals ----------------

class EvalRun(BaseModel):
    agent_id: str
    revision: int | None = None
    suite: str
    repeat: int = Field(default=1, ge=1, le=10)


async def _run_eval(run_id: str, cfg: dict[str, Any], suite: str, repeat: int) -> None:
    from voice_runtime.studio_platform.evals.runner import run_suite

    try:
        rep = await run_suite(cfg, suite, repeat)
        db.x("UPDATE eval_runs SET status='done', pass_rate=?, report=?, finished_at=? WHERE id=?",
             (rep["pass_rate"], json.dumps(rep, ensure_ascii=False), now(), run_id))
    except Exception as e:
        db.x("UPDATE eval_runs SET status='failed', report=?, finished_at=? WHERE id=?",
             (json.dumps({"error": f"{type(e).__name__}: {e}"}), now(), run_id))


@app.post("/v1/evals/run")
async def eval_run(body: EvalRun, p: Principal = Depends(require(CREATOR))):
    v = version(body.agent_id, body.revision)
    if body.suite not in v["config"].get("eval_suites", []):
        raise err(422, "unknown_suite", f"{body.suite} is not one of this agent's suites {v['config'].get('eval_suites')}")
    rid = f"evr_{uuid.uuid4().hex[:10]}"
    db.x("INSERT INTO eval_runs(id, agent_id, revision, suite, repeat, status, created_by, created_at, pins) VALUES (?,?,?,?,?,?,?,?,?)",
         (rid, body.agent_id, v["revision"], body.suite, body.repeat, "running", p.subject, now(), json.dumps(v["pins"])))
    asyncio.get_running_loop().create_task(_run_eval(rid, v["config"], body.suite, body.repeat))
    return {"run_id": rid, "status": "running", "revision": v["revision"]}


@app.get("/v1/evals")
def list_evals(agent: str | None = None, p: Principal = Depends(require())):
    sql, args = "SELECT id, agent_id, revision, suite, repeat, status, pass_rate, created_at, finished_at FROM eval_runs", ()
    if agent:
        sql, args = sql + " WHERE agent_id=?", (agent,)
    return {"items": db.q(sql + " ORDER BY created_at DESC LIMIT 100", args), "next_cursor": None}


@app.get("/v1/evals/{run_id}")
def get_eval(run_id: str, p: Principal = Depends(require())):
    r = db.one("SELECT * FROM eval_runs WHERE id=?", (run_id,))
    if not r:
        raise err(404, "not_found", run_id)
    r["report"] = j(r["report"], None)
    return r


@app.get("/v1/evals/suites/{agent_id}")
def suites(agent_id: str, p: Principal = Depends(require())):
    v = version(agent_id, None)
    out = []
    for s in v["config"].get("eval_suites", []):
        path = suite_format.suite_path(s)
        cases = sum(1 for line in path.read_text(encoding="utf-8").splitlines()[1:] if line.strip()) if path.is_file() else 0
        out.append({"suite": s, "cases": cases})
    return {"items": out}


# ---------------- overview ----------------

def _pct(vals: list[float], q: float) -> int | None:
    if not vals:
        return None
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return round(s[i] * 1000)


STAGES = [("transcription_delay", "Speech-to-text final"), ("end_of_turn_delay", "End of turn"),
          ("llm_node_ttft", "Reply first token"), ("tts_node_ttfb", "TTS first audio"), ("e2e_latency", "User stops → agent speaks")]


@app.get("/v1/overview")
def overview(range: str = "7d", agent: str | None = None, include_tests: bool = True, p: Principal = Depends(require())):
    since = time.time() - {"today": 86400, "7d": 7 * 86400, "30d": 30 * 86400}.get(range, 7 * 86400)
    sql, args = "SELECT * FROM calls WHERE created_at >= ?", [since]
    if agent:
        sql += " AND agent_id=?"
        args.append(agent)
    if not include_tests:
        sql += " AND is_test=0"
    calls = db.q(sql, tuple(args))
    ids = [c["id"] for c in calls]
    turns = []
    if ids:
        marks = ",".join("?" * len(ids))
        turns = db.q(f"SELECT * FROM turns WHERE call_id IN ({marks})", tuple(ids))
        events = db.q(f"SELECT kind, data FROM call_events WHERE call_id IN ({marks}) AND kind IN ('false_interruption','error')", tuple(ids))
    else:
        events = []
    by_disp: dict[str, int] = {}
    for c in calls:
        by_disp[c["disposition"] or ("live" if c["status"] == "live" else "pending")] = by_disp.get(c["disposition"] or ("live" if c["status"] == "live" else "pending"), 0) + 1
    stage_vals = {k: [] for k, _ in STAGES}
    for t in turns:
        m = j(t["metrics"], {})
        for k in stage_vals:
            if isinstance(m.get(k), (int, float)):
                stage_vals[k].append(float(m[k]))
    agent_turns = [t for t in turns if t["agent_text"]]
    tags: dict[str, int] = {}
    for q in (db.q(f"SELECT auto_tags FROM qa_reviews WHERE call_id IN ({','.join('?' * len(ids))})", tuple(ids)) if ids else []):
        for tg in j(q["auto_tags"], []):
            tags[tg] = tags.get(tg, 0) + 1
    e2e = stage_vals["e2e_latency"]
    return {
        "range": range, "agent": agent,
        "tiles": {
            "calls": len(calls),
            "live_calls": sum(1 for c in calls if c["status"] == "live"),
            "test_calls": sum(1 for c in calls if c["is_test"]),
            "failed_calls": sum(1 for c in calls if c["status"] == "failed"),
            "sealed": by_disp.get("sealed", 0),
            "info_given": by_disp.get("info_given", 0),
            "consent_refused": by_disp.get("consent_refused", 0),
            "turns": len(agent_turns),
            "interrupted_turns": sum(1 for t in turns if t["interrupted"]),
            "false_interruptions": sum(1 for e in events if e["kind"] == "false_interruption"),
            "provider_errors": sum(1 for e in events if e["kind"] == "error"),
            "latency_p50_ms": _pct(e2e, 0.5), "latency_p90_ms": _pct(e2e, 0.9),
        },
        "dispositions": [{"disposition": k, "count": v} for k, v in sorted(by_disp.items(), key=lambda x: -x[1])],
        "latency_by_stage": [{"stage": k, "label": lbl, "n": len(stage_vals[k]), "p50": _pct(stage_vals[k], 0.5), "p90": _pct(stage_vals[k], 0.9)} for k, lbl in STAGES],
        "failure_reasons": [{"code": k, "count": v} for k, v in sorted(tags.items(), key=lambda x: -x[1])],
        "latency_clock": "server (LiveKit ChatMessage.metrics); client playback clock not measured yet",
        "funnel": _funnel(calls, turns),
        "alerts": _alerts(calls, events),
        "providers": _providers(calls),
    }


def _funnel(calls: list[dict[str, Any]], turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Civic calls only: started -> consented -> reached the confirm step -> sealed -> sent (sandbox counts)."""
    civic = {c["id"] for c in calls if c["agent_id"] == "civic-grievance"}
    consented, confirm = set(), set()
    for t in turns:
        if t["call_id"] not in civic:
            continue
        d = j(t["decision"], {})
        if d.get("kind") == "consent_granted":
            consented.add(t["call_id"])
        if (d.get("kind") == "flow_turn" and d.get("missing_slots") == []) or (d.get("confirmation_count") or 0) > 0:
            confirm.add(t["call_id"])
    ids = list(civic)
    sealed = sent = 0
    if ids:
        marks = ",".join("?" * len(ids))
        sealed = db.one(f"SELECT COUNT(*) n FROM cases WHERE call_id IN ({marks})", tuple(ids))["n"]
        sent = db.one(f"SELECT COUNT(*) n FROM cases WHERE call_id IN ({marks}) AND status IN ('SENT','ACKNOWLEDGED','RESOLVED','CLOSED')", tuple(ids))["n"]
    return [{"step": "Civic calls started", "n": len(civic)}, {"step": "Consent given", "n": len(consented)},
            {"step": "Reached read-back", "n": len(confirm)}, {"step": "Sealed by the caller", "n": sealed},
            {"step": "Sent (sandbox)", "n": sent}]


def _n(k: int, one: str, many: str) -> str:
    return f"{k} {one if k == 1 else many}"


def _alerts(calls: list[dict[str, Any]], events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Derived from recorded rows only; no alert rule engine exists yet."""
    out = []
    errs = [j(e["data"], {}) for e in events if e["kind"] == "error"]
    if errs:
        kinds: dict[str, int] = {}
        for e in errs:
            k = f"{e.get('source') or '?'}: {e.get('error') or '?'}"
            kinds[k] = kinds.get(k, 0) + 1
        out.append({"level": "bad", "title": _n(len(errs), "provider error", "provider errors"), "detail": ", ".join(f"{k} ×{v}" for k, v in kinds.items())})
    dead = db.one("SELECT COUNT(*) n FROM outbox WHERE status='dead'")["n"]
    if dead:
        out.append({"level": "bad", "title": _n(dead, "outbox item", "outbox items") + " in the dead-letter queue", "detail": "Post-call → Outbox → Retry"})
    failed = sum(1 for c in calls if c["status"] == "failed")
    if failed:
        out.append({"level": "warn", "title": _n(failed, "call", "calls") + " failed", "detail": "open Calls, filter by status"})
    abandoned = sum(1 for c in calls if c["disposition"] == "abandoned")
    if abandoned:
        out.append({"level": "warn", "title": _n(abandoned, "call", "calls") + " abandoned", "detail": "the caller hung up before an outcome"})
    stuck = sum(1 for c in calls if c["status"] == "live" and (time.time() - (c["started_at"] or c["created_at"])) > 1800)
    if stuck:
        out.append({"level": "warn", "title": _n(stuck, "call", "calls") + " live for over 30 min", "detail": "the worker may have lost them"})
    return out


def _providers(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The providers the most recent call per agent froze at start (from call_started)."""
    seen: dict[str, dict[str, Any]] = {}
    for c in sorted(calls, key=lambda x: -(x["started_at"] or x["created_at"] or 0)):
        if c["agent_id"] in seen or not c["providers"]:
            continue
        pv = j(c["providers"], {}) or {}
        seen[c["agent_id"]] = {"agent_id": c["agent_id"], "at": c["started_at"],
                               "items": [{"role": k, "class": (v or {}).get("class"), "model": (v or {}).get("model")} for k, v in pv.items() if isinstance(v, dict)]}
    return list(seen.values())


# ---------------- public case status (citizen receipt + history) ----------------

_CASE_ID = re.compile(r"^CASE-[A-F0-9]{6,16}$")


@app.get("/v1/public/cases/{case_id}")
def public_case(case_id: str, request: Request):
    """Status only, for the caller who holds the case id (their receipt): no slots, no petition, no call link.
    The sandbox flag is always returned so the page can say plainly that nothing reached an office."""
    if not _CASE_ID.match(case_id or ""):
        raise err(404, "not_found", "no such case")
    if not public_case_limiter.hit(client_key(request)):
        raise err(429, "rate_limited", "too many status checks; try again in a minute")
    c = db.one("SELECT id, status, sandbox, office_reference, created_at, updated_at FROM cases WHERE id=?", (case_id,))
    if not c:
        raise err(404, "not_found", "no such case")
    steps = db.q("SELECT to_status, actor, at FROM case_transitions WHERE case_id=? ORDER BY id", (case_id,))
    return {"case_id": c["id"], "status": c["status"], "sandbox": bool(c["sandbox"]), "office_reference": c["office_reference"],
            "created_at": c["created_at"], "updated_at": c["updated_at"],
            "timeline": [{"status": x["to_status"], "by": "caller" if x["actor"] == "caller" else ("office" if x["actor"] == "office" else "system"), "at": x["at"]} for x in steps]}


# ---------------- agent runtime facts (config panels) ----------------

@app.get("/v1/agents/{agent_id}/runtime")
def agent_runtime(agent_id: str, p: Principal = Depends(require())):
    """What the agent's code enforces, read from the files it runs: hazard rules, tools, slots, redaction kinds.
    Not editable here: these ship with the image (versioning them per revision is open work)."""
    a = db.one("SELECT id FROM agents WHERE id=?", (agent_id,))
    if not a:
        raise err(404, "not_found", agent_id)
    cfg = version(agent_id, None)["config"]
    out: dict[str, Any] = {"agent_id": agent_id, "architecture": cfg.get("architecture"), "source": "image"}
    if cfg.get("architecture") == "civic_flow":
        import yaml as _yaml
        assets = PACKAGE / "workflow" / "civic" / "assets"
        prov = _yaml.safe_load((assets / "config/providers.yaml").read_text(encoding="utf-8"))
        loc = _yaml.safe_load((assets / prov["active_locale"]).read_text(encoding="utf-8"))
        wf = _yaml.safe_load((assets / prov["active_workflow"]).read_text(encoding="utf-8"))
        out["hazard_rules"] = [{"code": r.get("code"), "priority": r.get("priority"), "keywords": r.get("keywords", []),
                                "emergency_number": r.get("emergency_number"), "spoken_response": r.get("spoken_response")}
                               for r in loc.get("emergency_rules", [])]
        out["hazard_rules_file"] = prov["active_locale"]
        out["tools"] = [{"name": k, **{kk: vv for kk, vv in (v or {}).items()}} for k, v in (wf.get("tools") or {}).items()]
        out["slots"] = [{"name": k, "required": bool((v or {}).get("required")), "pii": bool((v or {}).get("pii")),
                         "derived": bool((v or {}).get("derived")), "prompt": (v or {}).get("prompt")} for k, v in (wf.get("slots") or {}).items()]
        out["workflow_file"] = prov["active_workflow"]
        out["checks_before_speech"] = [
            {"name": "Seal in code", "detail": "two confirmations of the same draft revision, counted by the flow engine; the screen counts once"},
            {"name": "No human offer", "detail": "no handoff queue exists; 'connect me' gets a plain 'none available' (civic_repair.py)"},
            {"name": "No repeat", "detail": "the same reply is never spoken twice in a row"},
            {"name": "Code-only replies", "detail": "CodeOnlyLLM raises if any LLM is called"}]
    else:
        from voice_runtime.voice.agents.helpline import HelplineKB
        kb = HelplineKB()
        out["tools"] = [{"name": "retrieval", "detail": f"top {cfg.get('top_k', 2)} entries from the helpline knowledge file ({len(kb.entries)} entries)"}]
        out["checks_before_speech"] = [{"name": "Number check", "detail": "every sentence is dropped unless each number in it appears in the retrieved entries"}]
        out["hazard_rules"] = []
    out["redaction_kinds"] = [{"kind": "phone", "example": "10-digit or 5+5 numbers"}, {"kind": "email", "example": "name@domain"},
                              {"kind": "government id", "example": "Aadhaar-like 4-4-4 digits, PAN"}, {"kind": "otp", "example": "OTP/PIN codes"}]
    out["redaction_keeps"] = "ward N, zone, case ids, ticket numbers"
    return out


class HazardTest(BaseModel):
    text: str


@app.post("/v1/agents/{agent_id}/hazard-test")
def hazard_test(agent_id: str, body: HazardTest, p: Principal = Depends(require(CREATOR))):
    """Run one sentence through the same deterministic hazard table the civic flow uses (no call, nothing stored)."""
    import yaml as _yaml

    from voice_runtime.workflow.civic.core.safety_guard import SafetyGuard
    assets = PACKAGE / "workflow" / "civic" / "assets"
    prov = _yaml.safe_load((assets / "config/providers.yaml").read_text(encoding="utf-8"))
    loc = _yaml.safe_load((assets / prov["active_locale"]).read_text(encoding="utf-8"))
    v = SafetyGuard(loc).check_deterministic(body.text[:500])
    return {"triggered": v.triggered, "priority": v.priority, "rule_code": v.rule_code, "emergency_number": v.emergency_number,
            "matched_keyword": v.matched_keyword, "spoken_response": v.spoken_response}


# ---------------- cases & outbox ----------------

@app.get("/v1/cases")
def list_cases(status: str | None = None, p: Principal = Depends(require())):
    sql, args = "SELECT id, call_id, agent_id, status, channel_id, sandbox, office_reference, created_at, updated_at FROM cases", ()
    if status:
        sql, args = sql + " WHERE status=?", (status,)
    return {"items": db.q(sql + " ORDER BY created_at DESC LIMIT 200", args), "next_cursor": None}


@app.get("/v1/cases/{case_id}")
def get_case(case_id: str, p: Principal = Depends(require())):
    c = db.one("SELECT * FROM cases WHERE id=?", (case_id,))
    if not c:
        raise err(404, "not_found", case_id)
    from voice_runtime.workflow.postcall.engine import redact

    personal = REVIEWER in p.roles
    if personal:
        db.audit(p.subject, p.role, "case.read", case_id)
    c["slots"] = j(c["slots"], {}) if personal else redact(j(c["slots"], {}))
    c["transitions"] = db.q("SELECT from_status, to_status, actor, reason, at FROM case_transitions WHERE case_id=? ORDER BY id", (case_id,))
    c["outbox"] = db.q("SELECT id, kind, status, attempts, last_error, updated_at FROM outbox WHERE case_id=?", (case_id,))
    ob = [o["id"] for o in c["outbox"]]
    c["receipts"] = db.q(f"SELECT action, outcome, sandbox, external_reference, at FROM receipts WHERE outbox_id IN ({','.join('?' * len(ob))}) ORDER BY id", tuple(ob)) if ob else []
    raw = j(db.one("SELECT slots FROM cases WHERE id=?", (case_id,))["slots"], {})
    # routing evidence: which slots decided the office, with what the resolver derived (no personal fields)
    c["routing"] = {k: raw.get(k) for k in ("category", "location_address", "ward", "zone", "jurisdiction", "target_agency", "duration") if raw.get(k)} if personal else {k: raw.get(k) for k in ("category", "ward", "zone", "jurisdiction", "target_agency") if raw.get(k)}
    if not c.get("petition") and personal:
        from voice_runtime.workflow.civic.draft import build_draft
        c["petition"] = build_draft(raw, case_id, 1, sealed=True)["text"]
    elif not personal:
        c["petition"] = None
        c["petition_hidden"] = "the petition holds the caller's words; only a Reviewer can read it"
    return c



@app.get("/v1/outbox")
def list_outbox(status: str | None = None, p: Principal = Depends(require())):
    sql, args = "SELECT id, kind, call_id, case_id, status, attempts, max_attempts, last_error, next_attempt_at, updated_at FROM outbox", ()
    if status:
        sql, args = sql + " WHERE status=?", (status,)
    return {"items": db.q(sql + " ORDER BY updated_at DESC LIMIT 200", args),
            "completion": db.q("SELECT call_id, status, steps, attempts, last_error, updated_at FROM completion_jobs ORDER BY updated_at DESC LIMIT 50")}


@app.post("/v1/outbox/{outbox_id}/retry")
def outbox_retry(outbox_id: str, p: Principal = Depends(require(OPERATIONS))):
    if not retry_dead(db, outbox_id):
        raise err(409, "not_dead", "only dead-letter items can be retried")
    db.audit(p.subject, p.role, "outbox.retry", outbox_id)
    return {"ok": True}


@app.get("/v1/review/drafts")
def review_queue(p: Principal = Depends(require(REVIEWER))):
    """Stored drafts, newest first, with their call and versions; redacted before they leave the API."""
    store = review.draft_store()
    if store is None:
        return {"items": [], "source": "no draft store configured (STUDIO_DRAFT_DB_PATH)"}
    items = [d | {"call": db.one("SELECT agent_id, revision, created_at, status FROM calls WHERE id=?", (d["call_id"],))}
             for d in review.list_drafts(store)]
    return {"items": review.redact(items)}


@app.get("/v1/review/drafts/{call_id}")
def review_draft(call_id: str, p: Principal = Depends(require(REVIEWER))):
    store = review.draft_store()
    d = review.draft_summary(store, call_id) if store else None
    if d is None:
        raise err(404, "not_found", f"no stored draft for {call_id}")
    db.audit(p.subject, p.role, "review.read", call_id)
    c = db.one("SELECT * FROM calls WHERE id=?", (call_id,))
    turns = db.q("SELECT n, user_text, agent_text, interrupted, decision, at FROM turns WHERE call_id=? ORDER BY n", (call_id,))
    for t in turns:
        t["decision"] = j(t["decision"], None)
    pins = j(c["pins"], {}) if c else {}
    agent_version = ({"agent_id": c["agent_id"], "revision": c["revision"], "release": (pins or {}).get("release")}
                     if c else None)
    return review.redact({**d, "turns": turns, "agent_version": agent_version})


class Purge(BaseModel):
    dry_run: bool = False


@app.post("/v1/ops/retention/purge")
def retention_purge(body: Purge, p: Principal = Depends(require(OPERATIONS))):
    policy = load_policy()
    if not policy:
        raise err(503, "no_retention_policy", "retention.yaml is missing")
    deleted = purge(db, now(), policy, dry_run=body.dry_run)
    db.audit(p.subject, p.role, "retention.purge", "", {"deleted": deleted, "dry_run": body.dry_run})
    return {"deleted": deleted, "dry_run": body.dry_run}


@app.get("/v1/audit")
def audit(p: Principal = Depends(require(OPERATIONS))):
    return {"items": [{**a, "detail": j(a["detail"], {})} for a in db.q("SELECT * FROM audit ORDER BY id DESC LIMIT 200")]}


# ---------------- internal (worker -> API) ----------------

@app.get("/internal/calls/{call_id}/snapshot", dependencies=[Depends(service)])
def snapshot(call_id: str):
    c = call_row(call_id)
    return {"call_id": call_id, "agent_id": c["agent_id"], "revision": c["revision"], "config": j(c["snapshot"], {}),
            "pins": j(c["pins"], None)}


class Events(BaseModel):
    events: list[dict[str, Any]]


def _squash(t: str | None) -> str:
    return "".join((t or "").split())


def _reply_turn(call_id: str, cur: int, text: str) -> int | None:
    """Which turn an assistant message belongs to: the oldest recent turn still without a reply whose decision
    produced this text (an interrupted reply is a prefix of the decided text). Falls back to the newest turn if it
    has no reply yet. None: no turn explains it."""
    said = _squash(text)
    rows = db.q("SELECT n, agent_text, decision FROM turns WHERE call_id=? AND n>=? ORDER BY n", (call_id, max(0, cur - 4)))
    for r in rows:
        if r["agent_text"]:
            continue
        decided = _squash(j(r["decision"], {}).get("tts_text"))
        if said and decided and (decided.startswith(said) or said.startswith(decided) or decided[:24] == said[:24]):
            return r["n"]
    last = rows[-1] if rows else None
    if last and not last["agent_text"] and not j(last["decision"], {}).get("tts_text"):
        return last["n"]
    return None


def _ingest(call_id: str, ev: dict[str, Any]) -> None:
    kind, data, at = ev["kind"], ev.get("data") or {}, float(ev.get("at") or now())
    inserted = db.x("INSERT OR IGNORE INTO call_events(call_id, seq, kind, at, data) VALUES (?,?,?,?,?)",
                    (call_id, int(ev["seq"]), kind, at, json.dumps(data, ensure_ascii=False)))
    if not inserted:
        return  # duplicate delivery from the recorder's retry: already applied
    cur = db.one("SELECT MAX(n) n FROM turns WHERE call_id=?", (call_id,))["n"]
    if kind == "call_started":
        db.x("UPDATE calls SET status='live', started_at=?, providers=? WHERE id=?", (at, json.dumps(data.get("providers")), call_id))
    elif kind == "message" and data.get("role") == "user":
        # A code-driven agent decides inside llm_node, before LiveKit adds the user message, so the decision
        # may already have opened this turn (marked _awaiting_user_msg). Attach to it instead of opening another.
        t = db.one("SELECT n, metrics FROM turns WHERE call_id=? AND n=?", (call_id, cur)) if cur is not None else None
        tm = j(t["metrics"], {}) if t else {}
        if t and tm.pop("_awaiting_user_msg", False):
            db.x("UPDATE turns SET user_text=?, user_confidence=?, metrics=? WHERE call_id=? AND n=?",
                 (data.get("text"), data.get("confidence"), json.dumps({**tm, **(data.get("metrics") or {})}), call_id, cur))
        else:
            n = 1 if cur is None else cur + 1
            db.x("INSERT INTO turns(call_id, n, user_text, user_confidence, metrics, at) VALUES (?,?,?,?,?,?)",
                 (call_id, n, data.get("text"), data.get("confidence"), json.dumps(data.get("metrics") or {}), at))
    elif kind == "message" and data.get("role") == "assistant":
        text_in = data.get("text") or ""
        if cur is None:
            db.x("INSERT INTO turns(call_id, n, agent_text, interrupted, metrics, at) VALUES (?,?,?,?,?,?)",
                 (call_id, 0, text_in, 1 if data.get("interrupted") else 0, json.dumps(data.get("metrics") or {}), at))
        else:
            n = _reply_turn(call_id, cur, text_in)
            if n is None:
                # a reply no decision explains (silence nudge, a second say): its own agent-only turn, never glued
                # onto another turn's reply (owner's first call: an interrupted reply merged with the next one)
                n = cur + 1
                db.x("INSERT INTO turns(call_id, n, agent_text, interrupted, metrics, at) VALUES (?,?,?,?,?,?)",
                     (call_id, n, text_in, 1 if data.get("interrupted") else 0, json.dumps(data.get("metrics") or {}), at))
            else:
                t = db.one("SELECT metrics FROM turns WHERE call_id=? AND n=?", (call_id, n))
                m = {**j(t["metrics"], {}), **(data.get("metrics") or {})}
                db.x("UPDATE turns SET agent_text=?, interrupted=MAX(interrupted, ?), metrics=? WHERE call_id=? AND n=?",
                     (text_in, 1 if data.get("interrupted") else 0, json.dumps(m), call_id, n))
    elif kind == "decision":
        sealed = data.pop("sealed_case", None)
        t = db.one("SELECT user_text, agent_text, decision FROM turns WHERE call_id=? AND n=?", (call_id, cur)) if cur is not None else None
        if data.get("source") == "screen" or data.get("kind") == "screen_confirm_refused":
            # a button press is its own turn; no spoken user message will follow it
            n = 1 if cur is None else cur + 1
            db.x("INSERT INTO turns(call_id, n, user_text, decision, metrics, at) VALUES (?,?,?,?,?,?)",
                 (call_id, n, data.get("user_text") or "[screen]", json.dumps(data, ensure_ascii=False), "{}", at))
        elif t and t["user_text"] is not None and not t["agent_text"] and not t["decision"]:
            n = cur  # decision after the user message (LLM agents decide at the end of llm_node)
            db.x("UPDATE turns SET decision=? WHERE call_id=? AND n=?", (json.dumps(data, ensure_ascii=False), call_id, n))
        else:
            n = 1 if cur is None else cur + 1  # decision first: open the turn, the user message will attach
            db.x("INSERT INTO turns(call_id, n, user_text, decision, metrics, at) VALUES (?,?,?,?,?,?)",
                 (call_id, n, data.get("user_text"), json.dumps(data, ensure_ascii=False), json.dumps({"_awaiting_user_msg": True}), at))
        if sealed:
            c = call_row(call_id)
            sandbox = j(c["snapshot"], {}).get("delivery", {}).get("mode", "sandbox") != "live"
            create_sealed_case(db, case=sealed, call_id=call_id, agent_id=c["agent_id"], sandbox=sandbox)
    elif kind in ("closed", "call_finished"):
        db.x("UPDATE calls SET ended_at=COALESCE(ended_at, ?), end_reason=COALESCE(end_reason, ?), status=CASE WHEN status='live' THEN 'ending' ELSE status END WHERE id=?",
             (at, data.get("reason"), call_id))
        enqueue_completion(db, call_id)


@app.post("/internal/calls/{call_id}/events", dependencies=[Depends(service)])
def ingest(call_id: str, body: Events):
    call_row(call_id)
    for ev in sorted(body.events, key=lambda e: int(e.get("seq", 0))):
        _ingest(call_id, ev)
    return {"ok": True, "received": len(body.events)}


# ---------------- studio static ----------------

@app.get("/studio-config.json")
def studio_config():
    return {"livekit_url": os.environ.get("LIVEKIT_PUBLIC_URL", "ws://localhost:7880"),
            "public_agents": [x for x in os.environ.get("STUDIO_PUBLIC_AGENTS", "").split(",") if x]}


if STUDIO_DIR.exists():
    app.mount("/assets", StaticFiles(directory=STUDIO_DIR / "assets"), name="assets")

    @app.get("/")
    def index():
        return FileResponse(STUDIO_DIR / "index.html")

    @app.get("/call")
    def citizen():
        return FileResponse(STUDIO_DIR / "call.html")
