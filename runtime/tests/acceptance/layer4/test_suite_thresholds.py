"""Every deterministic case in every suite must pass. A suite sampled by an LLM declares its pass rate in its
file, approved by a Publisher.

Bugs caught: one failed deterministic case passing the gate; a deterministic suite declaring a pass rate; an
LLM-sampled suite with no approver; an approver who is not a Publisher.
"""

from __future__ import annotations

import json
import shutil

import pytest

from voice_runtime.studio_platform.evals import suite_format
from voice_runtime.studio_platform.evals.suite_format import SuiteError, load_suite

from .conftest import AGENT, REQUIRED_SUITES, headers

pytestmark = pytest.mark.layer4

CASE = {"id": "c1", "source": "synthetic", "locale": "default_en", "turns": [{"say": "hello", "expect": {}}]}


def write_suite(path, header):
    path.write_text("\n".join(json.dumps(x) for x in (header, CASE)) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("name", [s for s in REQUIRED_SUITES if s not in ("emergency", "filing_claims")])
def test_one_failed_deterministic_case_blocks_publish(studio, name):
    rev = studio.revision("devi")
    studio.run_suites("devi", rev, {name: [True] * 19 + [False]})
    r = studio.publish("ravi", rev)
    assert r.status_code == 409, r.text


def test_a_deterministic_suite_cannot_declare_a_pass_rate(tmp_path):
    header = {"suite": "x", "version": "1.0.0", "sampling": "deterministic", "rule": {"min_pass_rate": 0.9},
              "source_policy": "synthetic_or_redacted"}
    with pytest.raises(SuiteError):
        load_suite(write_suite(tmp_path / "x.jsonl", header))


def test_an_llm_sampled_suite_needs_an_approver(tmp_path):
    header = {"suite": "x", "version": "1.0.0", "sampling": "llm", "rule": {"min_pass_rate": 0.9},
              "source_policy": "synthetic_or_redacted"}
    with pytest.raises(SuiteError):
        load_suite(write_suite(tmp_path / "x.jsonl", header))
    header["rule"]["approved_by"] = "ravi"
    assert load_suite(write_suite(tmp_path / "x.jsonl", header)).rule == {"min_pass_rate": 0.9, "approved_by": "ravi"}


@pytest.mark.parametrize(("approver", "expected"), [("devi", 409), ("ravi", 200)])
def test_an_llm_sampled_pass_rate_counts_only_when_a_publisher_approved_it(studio, tmp_path, monkeypatch, approver, expected):
    suites = tmp_path / "suites"
    shutil.copytree(suite_format.SUITES, suites)
    header = {"suite": "paraphrase", "version": "1.0.0", "sampling": "llm",
              "rule": {"min_pass_rate": 0.9, "approved_by": approver}, "source_policy": "synthetic_or_redacted"}
    write_suite(suites / "paraphrase.jsonl", header)
    monkeypatch.setattr(suite_format, "SUITES", suites)

    cfg = studio.seed_config()
    cfg["eval_suites"] = [*REQUIRED_SUITES, "paraphrase"]
    rev = studio.revision("devi", cfg)
    studio.run_suites("devi", rev, {"paraphrase": [True] * 19 + [False]})  # the required five pass
    r = studio.client.post("/v1/evals/run", headers=headers("devi"),
                           json={"agent_id": AGENT, "revision": rev, "suite": "paraphrase"})
    assert r.status_code == 200, r.text
    studio.wait_eval("devi", r.json()["run_id"])
    assert studio.publish("ravi", rev).status_code == expected
