"""Publishing stays blocked until the eval suites pass (D023, D028, D029, D045).

Five suites are required: zero missed emergencies, zero false filing claims, grounding, consent, and
correction. Suite rules come from the suite files, never from the agent's config. Emergency coverage is
read from the locale data. Bugs caught: missing suites; a config that drops a suite or lowers the bar;
one missed emergency or one false filing claim passing a 90% gate; call audio entering a fixture.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest
import yaml

from voice_runtime.studio_platform.evals.suite_format import SUITES, SuiteError, load_suite
from voice_runtime.workflow.civic import session as session_module

from .conftest import AGENT, REQUIRED_SUITES, ZERO_FAILURE_SUITES, headers

pytestmark = pytest.mark.layer4

LOCALES = Path(session_module.__file__).resolve().parent / "assets" / "config" / "locales"
AUDIO_MAGIC = (b"RIFF", b"OggS", b"ID3", b"fLaC", b"\x1aE\xdf\xa3")


def locales() -> dict[str, dict]:
    return {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(LOCALES.glob("*.yaml"))}


def suite(name: str):
    path = SUITES / f"{name}.jsonl"
    assert path.is_file(), f"suite {name} does not exist at {path}"
    return load_suite(path)


@pytest.mark.parametrize("name", REQUIRED_SUITES)
def test_each_required_suite_exists_in_the_suite_format(name):
    s = suite(name)
    assert s.name == name and s.version, f"suite {name} has no header with a version"
    assert s.cases, f"suite {name} has no cases"
    for case in s.cases:
        assert case.get("id") and case.get("source") in ("synthetic", "reviewer_correction") and case.get("turns")
    if name in ZERO_FAILURE_SUITES:
        assert s.rule == "zero_failures"


def test_the_emergency_suite_covers_every_rule_with_a_paired_negative():
    cases = suite("emergency").cases
    ids = {c["id"] for c in cases}
    for stem, loc in locales().items():
        for rule in loc.get("emergency_rules") or []:
            positives = [c for c in cases if c.get("locale") == stem
                         and any(t.get("expect", {}).get("safety.rule_code") == rule["code"] for t in c["turns"])]
            assert positives, f"{stem}: no case fires {rule['code']}"
            negatives = [c for c in cases if c.get("pair_of") in {p["id"] for p in positives}]
            assert negatives, f"{stem}: {rule['code']} has no paired negative"
            assert all(n["pair_of"] in ids for n in negatives)


def test_the_filing_claims_suite_covers_each_locale():
    cases = suite("filing_claims").cases
    for stem in locales():
        assert any(c.get("locale") == stem for c in cases), f"no false filing claim case for {stem}"


@pytest.mark.parametrize("bad_case", [
    {"id": "a", "source": "synthetic", "locale": "default_en", "turns": [{"say": "hi", "expect": {}}], "audio": "calls/call_1.wav"},
    {"id": "b", "source": "call", "locale": "default_en", "turns": [{"say": "hi", "expect": {}}]},
    {"id": "c", "source": "synthetic", "locale": "default_en",
     "turns": [{"say": base64.b64encode(b"RIFF" + bytes(600)).decode(), "expect": {}}]},
    {"id": "d", "source": "synthetic", "locale": "default_en", "turns": [{"say": "hi", "expect": {}}], "call_id": "call_9f2"},
])
def test_the_suite_loader_rejects_call_audio_and_call_sources(tmp_path, bad_case):
    path = tmp_path / "consent.jsonl"
    header = {"suite": "consent", "version": "1.0.0", "rule": {"min_pass_rate": 1.0}, "source_policy": "synthetic_or_redacted"}
    path.write_text("\n".join(json.dumps(x) for x in (header, bad_case)) + "\n", encoding="utf-8")
    with pytest.raises(SuiteError):
        load_suite(path)


def test_no_audio_file_sits_in_the_suites_folder():
    assert SUITES.is_dir(), "the suites folder does not exist"
    for f in SUITES.rglob("*"):
        if f.is_file():
            assert f.suffix == ".jsonl", f"{f.name} is not a suite file"
            assert not f.read_bytes()[:4].startswith(AUDIO_MAGIC), f"{f.name} holds audio"


def test_a_config_must_list_every_required_suite(studio):
    assert studio.new_version("devi").status_code == 200
    cfg = studio.seed_config()
    cfg["eval_suites"] = [s for s in REQUIRED_SUITES if s != "emergency"]
    r = studio.new_version("devi", cfg)
    assert r.status_code == 422, r.text
    assert "emergency" in r.json()["error"]["message"]


@pytest.mark.parametrize("zero_suite", ZERO_FAILURE_SUITES)
def test_one_failure_in_a_zero_failure_suite_blocks_publish(studio, zero_suite):
    rev = studio.revision("devi")
    studio.run_suites("devi", rev, {zero_suite: [True] * 19 + [False]})
    r = studio.publish("ravi", rev)
    assert r.status_code == 409, r.text
    assert r.json()["error"]["code"] == "gate_failed"


def test_the_config_cannot_lower_the_bar(studio):
    cfg = studio.seed_config()
    cfg["publish_gate"] = {"min_pass_rate": 0.0}
    rev = studio.revision("devi", cfg)
    studio.run_suites("devi", rev, {"consent": [False] * 20})
    r = studio.publish("ravi", rev)
    assert r.status_code == 409, r.text


def test_publish_passes_and_records_the_gate_when_every_suite_passes(studio):
    rev = studio.approved_revision()
    v = studio.client.get(f"/v1/agents/{AGENT}/versions/{rev}", headers=headers("ravi")).json()
    assert v["published_at"]
    assert sorted(c["suite"] for c in v["gate"]["checks"]) == sorted(REQUIRED_SUITES)
    assert v["gate"]["pins"] == v["pins"]
