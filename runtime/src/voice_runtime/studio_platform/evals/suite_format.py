"""Eval suite format for the publish gate.

One JSONL file per suite under `evals/suites/<name>.jsonl`:

    line 1  header  {"suite", "version", "sampling": "deterministic" | "llm", "rule", "source_policy": "synthetic_or_redacted"}
                    deterministic: rule is "zero_failures" (every case must pass)
                    llm:           rule is {"min_pass_rate": <0..1>, "approved_by": <Publisher subject>}
    line 2+ case    {"id", "source": "synthetic" | "reviewer_correction", "locale", "turns": [...],
                     "pair_of"?: <case id>, "tags"?: [...]}
                    a turn is {"say": <text>} or {"action": "consent" | "confirm"}, plus "expect": {...}

Cases are text. Real call audio never enters a suite: a case with an audio or recording reference, a call
ID, a call source, or an encoded blob is rejected.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SUITES = Path(__file__).resolve().parent / "suites"
REQUIRED_SUITES = ("emergency", "filing_claims", "grounding", "consent", "correction")
SOURCES = ("synthetic", "reviewer_correction")
FORBIDDEN_KEYS = re.compile(r"(?i)audio|recording|^(wav|pcm|call_id|room)$")
AUDIO_PATH = re.compile(r"(?i)\.(wav|pcm|mp3|ogg|opus|flac|webm|m4a)\b")
BLOB = re.compile(r"[A-Za-z0-9+/=_-]{256,}")


class SuiteError(ValueError):
    """A suite that fails validation. Nothing from it is run."""


@dataclass(frozen=True)
class Suite:
    name: str
    version: str
    rule: Any
    cases: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    sampling: str = "deterministic"


def _rule(header: dict[str, Any], where: str) -> Any:
    sampling, rule = header.get("sampling", "deterministic"), header.get("rule")
    if sampling == "deterministic":
        if rule != "zero_failures":
            raise SuiteError(f"{where}: a deterministic suite's rule is zero_failures, not {rule!r}")
        return rule
    if sampling == "llm":
        if not (isinstance(rule, dict) and set(rule) == {"min_pass_rate", "approved_by"}):
            raise SuiteError(f"{where}: an LLM-sampled suite declares min_pass_rate and the approving Publisher")
        if not (0 < float(rule["min_pass_rate"]) <= 1) or not str(rule["approved_by"]).strip():
            raise SuiteError(f"{where}: min_pass_rate must be in (0, 1] and approved_by named")
        return dict(rule)
    raise SuiteError(f"{where}: sampling must be deterministic or llm")


def _scan(value: Any, where: str) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if FORBIDDEN_KEYS.search(str(k)):
                raise SuiteError(f"{where}: key {k!r} is not allowed; cases are text, never call audio or call references")
            _scan(v, where)
    elif isinstance(value, list):
        for v in value:
            _scan(v, where)
    elif isinstance(value, str) and (AUDIO_PATH.search(value) or BLOB.search(value)):
        raise SuiteError(f"{where}: an audio path or encoded blob is not allowed in a case")


def _case(case: Any, where: str) -> dict[str, Any]:
    if not isinstance(case, dict) or not case.get("id"):
        raise SuiteError(f"{where}: a case needs an id")
    if case.get("source") not in SOURCES:
        raise SuiteError(f"{where}: source must be one of {SOURCES}, not {case.get('source')!r}")
    turns = case.get("turns")
    if not isinstance(turns, list) or not turns:
        raise SuiteError(f"{where}: a case needs turns")
    for t in turns:
        if not isinstance(t, dict) or not (isinstance(t.get("say"), str) or t.get("action") in ("consent", "confirm")):
            raise SuiteError(f"{where}: each turn says text or presses consent/confirm")
    _scan(case, where)
    return case


def load_suite(path: Path) -> Suite:
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        raise SuiteError(f"{path.name}: empty")
    try:
        rows = [json.loads(ln) for ln in lines]
    except json.JSONDecodeError as e:
        raise SuiteError(f"{path.name}: {e}") from e
    header = rows[0]
    if not isinstance(header, dict) or header.get("suite") != path.stem or not header.get("version"):
        raise SuiteError(f"{path.name}: line 1 is the header with suite (= file name) and version")
    if header.get("source_policy") != "synthetic_or_redacted":
        raise SuiteError(f"{path.name}: source_policy must be synthetic_or_redacted")
    rule = _rule(header, path.name)
    cases = tuple(_case(c, f"{path.name} line {i}") for i, c in enumerate(rows[1:], 2))
    ids = [c["id"] for c in cases]
    if len(set(ids)) != len(ids):
        raise SuiteError(f"{path.name}: duplicate case ids")
    for c in cases:
        if c.get("pair_of") and c["pair_of"] not in ids:
            raise SuiteError(f"{path.name}: {c['id']} pairs with unknown case {c['pair_of']}")
    return Suite(name=path.stem, version=str(header["version"]), rule=rule, cases=cases, sampling=header.get("sampling", "deterministic"))


def suite_path(name: str) -> Path:
    return SUITES / f"{name}.jsonl"
