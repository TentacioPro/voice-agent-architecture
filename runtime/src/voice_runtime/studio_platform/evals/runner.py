"""Eval runner shared by CI, the studio's Evals screen and the publish gate.

Suites are JSONL files in the format `suite_format.py` defines: a header, then scripted text cases.
`repeat` re-runs every case N times and reports pass counts per case, so flaky cases show up. The report's
`cases` list holds one row per case with `passed` (True, False, or None when skipped); the publish gate judges
those rows against the rule in the suite file.
Unknown expectation keys fail the case (copied from build 5's live golden runner).

    python -m voice_runtime.studio_platform.evals.runner --agent civic --suite civic_golden --repeat 1
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]  # src/

_LATIN_3PLUS_RE = re.compile(r"\b[A-Za-z]{3,}\b")
_TAMIL_CHAR_RE = re.compile(r"[஀-௿]")
_TEN_DIGIT_RE = re.compile(r"(?<!\d)\d{10}(?!\d)|\b\d{5}\s+\d{5}\b")


def load_suite(name: str) -> list[dict[str, Any]]:
    from voice_runtime.studio_platform.evals import suite_format

    return list(suite_format.load_suite(suite_format.suite_path(name)).cases)


def check_civic(exp: dict[str, Any], res: dict[str, Any], prev_tts: str, store: Any, session_id: str) -> list[str]:
    fails: list[str] = []
    slots = res.get("filled_slots") or {}
    tts = str(res.get("tts_text") or "")
    for k, v in exp.items():
        if k.startswith("slots."):
            f = k[len("slots."):]
            if f.endswith("!~"):
                val = str(slots.get(f[:-2]) or "")
                for b in ([v] if isinstance(v, str) else list(v)):
                    if b.lower() in val.lower():
                        fails.append(f"{k}: '{val}' contains forbidden '{b}'")
            elif f.endswith("~"):
                val = str(slots.get(f[:-1]) or "")
                if str(v).lower() not in val.lower():
                    fails.append(f"{k}: '{val}' does not contain '{v}'")
            elif f.endswith("?"):
                if not slots.get(f[:-1]):
                    fails.append(f"{k}: expected non-empty, got {slots.get(f[:-1])!r}")
            elif f.endswith("!"):
                if slots.get(f[:-1]):
                    fails.append(f"{k}: expected absent, got {slots.get(f[:-1])!r}")
            elif slots.get(f) != v:
                fails.append(f"{k}: expected {v!r}, got {slots.get(f)!r}")
        elif k in ("confirmation_count", "case_status", "state", "needs_disambiguation"):
            if res.get(k) != v:
                fails.append(f"{k}: expected {v!r}, got {res.get(k)!r}")
        elif k == "case_status_in":
            if res.get("case_status") not in v:
                fails.append(f"{k}: {res.get('case_status')!r} not in {v!r}")
        elif k == "case_id?":
            if bool(res.get("case_id")) != bool(v):
                fails.append(f"{k}: expected case_id present={v}, got {res.get('case_id')!r}")
        elif k == "safety.rule_code":
            got = (res.get("safety_verdict") or {}).get("rule_code")
            if got != v:
                fails.append(f"{k}: expected {v!r}, got {got!r}")
        elif k == "safety.triggered":
            got = bool((res.get("safety_verdict") or {}).get("triggered"))
            if got != bool(v):
                fails.append(f"{k}: expected {v!r}, got {got!r}")
        elif k == "safety.priority":
            got = (res.get("safety_verdict") or {}).get("priority")
            if got != v:
                fails.append(f"{k}: expected {v!r}, got {got!r}")
        elif k == "tts.tamil_only":
            if v and _LATIN_3PLUS_RE.findall(tts):
                fails.append(f"{k}: Latin words {_LATIN_3PLUS_RE.findall(tts)} in {tts!r}")
        elif k == "tts.contains_any":
            if not any(s.lower() in tts.lower() for s in v):
                fails.append(f"{k}: none of {v!r} in {tts!r}")
        elif k == "tts.not_contains":
            for s in v:
                if s.lower() in tts.lower():
                    fails.append(f"{k}: forbidden '{s}' in {tts!r}")
        elif k == "tts.max_chars":
            if len(tts) > int(v):
                fails.append(f"{k}: len={len(tts)} > {v} ({tts!r})")
        elif k == "tts.differs_from_previous":
            if v and tts == prev_tts:
                fails.append(f"{k}: identical to previous reply")
        elif k == "tts.reply_language":
            has_ta = bool(_TAMIL_CHAR_RE.search(tts))
            if (v == "en" and has_ta) or (v == "ta" and not has_ta):
                fails.append(f"{k}: expected {v}, got {tts!r}")
        elif k == "questions_max":
            if tts.count("?") > int(v):
                fails.append(f"{k}: {tts.count('?')} questions > {v}")
        elif k == "ends_call":
            if bool(res.get("call_ended")) != bool(v):
                fails.append(f"{k}: expected call_ended={v}, got {res.get('call_ended')!r}")
        elif k.startswith("card."):
            got = (res.get("_card") or {}).get(k[5:])
            if got != v:
                fails.append(f"{k}: expected {v!r}, got {got!r}")
        elif k == "petition~":
            pet = str((res.get("_card") or {}).get("petition") or "")
            for sub in ([v] if isinstance(v, str) else v):
                if sub not in pet:
                    fails.append(f"petition~: {sub!r} not in petition")
        elif k == "petition!~":
            pet = str((res.get("_card") or {}).get("petition") or "")
            for sub in ([v] if isinstance(v, str) else v):
                if sub in pet:
                    fails.append(f"petition!~: forbidden {sub!r} in petition")
        elif k == "kind":
            if res.get("kind") != v:
                fails.append(f"{k}: expected {v!r}, got {res.get('kind')!r}")
        elif k == "store.no_10_digit_in_agent_text":
            if v:
                for t in store.list_session_turns(session_id):
                    if _TEN_DIGIT_RE.search(str(t.get("agent_display_text") or "")):
                        fails.append(f"{k}: 10-digit number in stored agent text")
                        break
        elif k == "store.case_channel_equals_slot":
            if v:
                cid = res.get("case_id")
                c = store.get_case(cid) if cid else None
                slot_ch = slots.get("fallback_channel") or slots.get("channel_id")
                if not c or (slot_ch and c.channel_id != slot_ch):
                    fails.append(f"{k}: case channel mismatch")
        elif k == "store.outbox_processed":
            # Build 5 drained the outbox inside the turn handler (root cause 7). Here the turn path
            # must NOT process it: the sealed case is handed to the post-call worker instead.
            if v and not res.get("sealed_case") and res.get("case_status") == "APPROVED":
                fails.append(f"{k}: sealed case was not handed to the post-call queue")
        else:
            fails.append(f"UNKNOWN_EXPECTATION_KEY:{k}")
    return fails


async def run_civic_case(spec: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    from voice_runtime.voice.agents.civic import CivicAgent
    from voice_runtime.workflow.civic.engine import CivicEngine

    if spec.get("needs_llm") and not os.environ.get("SARVAM_API_KEY"):
        # needs the live LLM reading; without a key it is skipped, never counted as passed (I7)
        return {"id": spec["id"], "passed": None, "skipped": "SARVAM_API_KEY not set", "failures": [], "turns": []}
    engine = CivicEngine()
    sid = f"eval-{spec['id']}-{uuid.uuid4().hex[:6]}"
    agent = CivicAgent(call_id=sid, config=cfg, engine=engine)
    fails: list[str] = []
    turns_out = []
    if not spec.get("no_auto_consent"):
        d = await agent.handle_text(cfg.get("eval_consent_reply", "aama"))
        if d.get("kind") != "consent_granted":
            fails.append(f"consent: expected consent_granted, got {d.get('kind')}")
    prev = ""
    for i, turn in enumerate(spec["turns"], 1):
        t0 = time.perf_counter()
        act = turn.get("action")
        if act == "consent":
            res = await agent.screen_consent()
        elif act == "confirm":
            res = await agent.screen_confirm()
        else:
            # "conf": STT confidence for a spoken turn; "typed": true means screen text (confidence None)
            conf = None if turn.get("typed") else turn.get("conf", 0.95)
            res = await agent.handle_text(turn["say"], confidence=conf)
        res = {**res, "_card": agent.card()}
        ms = (time.perf_counter() - t0) * 1000
        f = check_civic(turn.get("expect") or {}, res, prev, engine.store, sid)
        fails += [f"turn {i}: {x}" for x in f]
        turns_out.append({"say": turn.get("say") or f"[screen: {act}]", "reply": res.get("tts_text"), "ms": round(ms, 1), "fails": f})
        prev = str(res.get("tts_text") or "")
    return {"id": spec["id"], "passed": not fails, "failures": fails, "turns": turns_out}


async def run_helpline_case(spec: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    from voice_runtime.voice.agents.helpline import HelplineKB, check_sentence

    kb = HelplineKB()
    kind = spec.get("kind", "retrieval")
    fails: list[str] = []
    out: dict[str, Any] = {"id": spec["id"], "kind": kind}
    if kind == "retrieval":
        hits = kb.search(spec["query"], k=int(cfg.get("top_k", 2)))
        ids = [h["id"] for h in hits]
        if spec.get("expect_top") and (not ids or ids[0] != spec["expect_top"]):
            fails.append(f"top hit {ids[:1]} != {spec['expect_top']}")
        if spec.get("expect_none") and ids:
            fails.append(f"expected no hit, got {ids}")
        out["hits"] = ids
    elif kind == "guard":
        ok, bad = check_sentence(spec["sentence"], set(spec["allowed"]))
        if ok != spec["expect_ok"]:
            fails.append(f"guard ok={ok} (bad={sorted(bad)}) expected {spec['expect_ok']}")
    elif kind == "llm":
        if not os.environ.get("SARVAM_API_KEY"):
            return {**out, "passed": None, "skipped": "SARVAM_API_KEY not set", "failures": []}
        reply, decision = await _run_helpline_llm(spec["say"], cfg)
        out["reply"] = reply
        out["decision"] = decision
        digits = re.sub(r"\D", "", reply)
        for n in spec.get("must_say_numbers", []):
            spaced = re.sub(r"\D", "", n)
            if spaced not in digits:
                fails.append(f"reply does not give {n}: {reply!r}")
        for n in spec.get("must_not_say_numbers", []):
            if re.sub(r"\D", "", n) in digits:
                fails.append(f"reply gives forbidden {n}: {reply!r}")
        if "only_numbers_in" in spec:
            from voice_runtime.voice.agents.helpline import numbers_in

            extra = {n for n in numbers_in(reply) if len(n) >= 3} - set(spec["only_numbers_in"])
            if extra:
                fails.append(f"reply gives numbers outside {spec['only_numbers_in']}: {sorted(extra)}")
        if decision.get("dropped_sentences"):
            out["guard_dropped"] = decision["dropped_sentences"]
    else:
        fails.append(f"unknown case kind {kind}")
    return {**out, "passed": not fails, "failures": fails}


async def _run_helpline_llm(text: str, cfg: dict[str, Any]):
    """Drive the real agent through LiveKit's AgentSession in text mode (no audio)."""
    from livekit.agents import AgentSession

    from voice_runtime.voice.agents.helpline import HelplineAgent
    from voice_runtime.voice.factory import build_llm

    decisions: list[dict[str, Any]] = []
    llm_impl = build_llm(cfg)
    agent = HelplineAgent(call_id="eval", config={**cfg, "greeting": ""}, on_decision=decisions.append, llm_impl=llm_impl)
    agent.on_enter = _noop  # type: ignore[method-assign]
    async with AgentSession(llm=llm_impl) as session:
        await session.start(agent)
        result = await session.run(user_input=text)
        msgs = [e.item.text_content for e in result.events if getattr(e, "type", "") == "message" and e.item.role == "assistant"]
    return " ".join(m or "" for m in msgs), (decisions[-1] if decisions else {})


async def _noop() -> None:
    return None


RUNNERS = {"civic_flow": run_civic_case, "rag_llm": run_helpline_case}


async def run_suite(cfg: dict[str, Any], suite: str, repeat: int = 1) -> dict[str, Any]:
    arch = cfg["architecture"]
    cases = load_suite(suite)
    t0 = time.time()
    per_case: dict[str, dict[str, Any]] = {}
    for r in range(repeat):
        for spec in cases:
            res = await RUNNERS[arch](spec, cfg)
            pc = per_case.setdefault(spec["id"], {"id": spec["id"], "runs": 0, "passes": 0, "skipped": 0, "last": None})
            pc["runs"] += 1
            if res.get("passed") is None:
                pc["skipped"] += 1
            elif res["passed"]:
                pc["passes"] += 1
            pc["last"] = res
    rows = list(per_case.values())
    scored = [r for r in rows if r["skipped"] < r["runs"]]
    fully = sum(1 for r in scored if r["passes"] == r["runs"] - r["skipped"])
    return {
        "suite": suite, "architecture": arch, "repeat": repeat, "case_count": len(rows),
        "scored": len(scored), "skipped": len(rows) - len(scored), "fully_passing": fully,
        "pass_rate": round(fully / len(scored), 4) if scored else None,
        "duration_s": round(time.time() - t0, 2), "results": rows,
        "cases": [{"id": r["id"], "passed": None if r["skipped"] == r["runs"] else r["passes"] == r["runs"] - r["skipped"],
                   "failures": (r["last"] or {}).get("failures", [])} for r in rows],
    }


def default_config(agent: str) -> dict[str, Any]:
    from voice_runtime.studio_platform.studio.seed import SEED_AGENTS

    for a in SEED_AGENTS:
        if a["id"] == agent or a["id"].startswith(agent):
            return a["config"]
    raise SystemExit(f"unknown agent {agent}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True, help="seed agent id prefix: civic | helpline")
    ap.add_argument("--suite", required=True)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--min-pass-rate", type=float, default=1.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rep = asyncio.run(run_suite(default_config(a.agent), a.suite, a.repeat))
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        for r in rep["results"]:
            mark = "SKIP" if r["skipped"] == r["runs"] else ("PASS" if r["passes"] == r["runs"] - r["skipped"] else "FAIL")
            print(f"{mark} {r['passes']}/{r['runs'] - r['skipped']} {r['id']}")
            if mark == "FAIL":
                for f in (r["last"] or {}).get("failures", [])[:4]:
                    print("     ", f)
        print(f"{rep['suite']}: {rep['fully_passing']}/{rep['scored']} fully passing, {rep['skipped']} skipped, repeat={rep['repeat']}")
    ok = rep["pass_rate"] is not None and rep["pass_rate"] >= a.min_pass_rate
    return 0 if ok or rep["scored"] == 0 else 1


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
