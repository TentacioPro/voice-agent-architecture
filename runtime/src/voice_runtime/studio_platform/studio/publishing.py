"""Publishing rules (D029): who counts as an editor, how a suite's run is judged, and the rollback target.

- Editors of a revision are everyone who authored any revision after the last published revision below it,
  up to and including it. None of them may publish it.
- A deterministic suite passes only when every case passed and none was skipped. An LLM-sampled suite passes
  at the rate its file declares, and only when the Publisher named as its approver still holds that role.
  The agent's config never sets a threshold.
- Rollback goes to the most recently published revision other than the current one, unless Operations names one.
"""

from __future__ import annotations

from typing import Any

from voice_runtime.studio_platform import pins as pinning
from voice_runtime.studio_platform.evals import suite_format
from voice_runtime.studio_platform.evals.suite_format import REQUIRED_SUITES, SuiteError, load_suite
from voice_runtime.studio_platform.studio.auth import people_with
from voice_runtime.studio_platform.studio.db import DB


def editors(db: DB, agent_id: str, revision: int) -> set[str]:
    base = db.one("SELECT MAX(revision) r FROM agent_versions WHERE agent_id=? AND revision<? AND published_at IS NOT NULL",
                  (agent_id, revision))["r"] or 0
    rows = db.q("SELECT created_by FROM agent_versions WHERE agent_id=? AND revision>? AND revision<=?", (agent_id, base, revision))
    return {r["created_by"] for r in rows if r["created_by"]}


def last_known_good(db: DB, agent_id: str, current: int | None) -> int | None:
    row = db.one("SELECT revision FROM agent_versions WHERE agent_id=? AND published_at IS NOT NULL AND revision IS NOT ?"
                 " ORDER BY published_at DESC, revision DESC LIMIT 1", (agent_id, current))
    return row["revision"] if row else None


def suite_problems(listed: list[str]) -> list[str]:
    problems = [f"eval_suites must include the required suite {s}" for s in REQUIRED_SUITES if s not in listed]
    for name in listed:
        path = suite_format.suite_path(name)
        if not path.is_file():
            problems.append(f"eval suite {name} does not exist")
            continue
        try:
            load_suite(path)
        except SuiteError as e:
            problems.append(f"eval suite {name} is invalid: {e}")
    return problems


def judge_suite(name: str, report: dict[str, Any]) -> dict[str, Any]:
    """One suite's latest run against the rule in its suite file."""
    try:
        suite = load_suite(suite_format.suite_path(name))
    except (OSError, SuiteError) as e:
        return {"suite": name, "ok": False, "reason": f"suite unreadable: {e}"}
    cases = report.get("cases") if isinstance(report.get("cases"), list) else []
    scored = [c for c in cases if c.get("passed") is not None]
    passed = sum(1 for c in scored if c["passed"] is True)
    out = {"suite": name, "suite_version": suite.version, "rule": suite.rule, "scored": len(scored),
           "passed": passed, "skipped": len(cases) - len(scored)}
    if not scored:
        return {**out, "ok": False, "reason": "no case was scored"}
    if suite.rule == "zero_failures":
        ok = passed == len(scored) and out["skipped"] == 0
        return {**out, "ok": ok, "reason": None if ok else "every deterministic case must pass"}
    approver = suite.rule["approved_by"]
    if approver not in people_with("publisher"):
        return {**out, "ok": False, "reason": f"the pass rate's approver {approver} is not a Publisher"}
    ok = passed / len(scored) >= float(suite.rule["min_pass_rate"])
    return {**out, "ok": ok, "reason": None if ok else f"pass rate below the approved {suite.rule['min_pass_rate']}"}


def stage_pin_problems(pins: dict[str, Any] | None, stage: str) -> list[str]:
    if not pins:
        return ["this version carries no pins"]
    if stage == "lab":
        return []
    packs = pins.get("packs") or {}
    problems = [f"{stage} needs the {name} pack pinned" for name in pinning.REQUIRED_OUTSIDE_LAB if name not in packs]
    if stage == "production":
        problems += [f"pack {name} is {p['status']}; production pins only reviewed packs"
                     for name, p in packs.items() if str(p.get("status", "")).startswith("candidate")]
    return problems
