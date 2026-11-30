"""Agent versions pin the definition, the release, and every data pack by version and sha256 (D023, D045).

Each pin names the file it was taken from, and the check recomputes the version and sha256 from that
file, so no data version is written here as a literal. Bugs caught: a version with no pins; a pin that
drifts from its file; a pack version that does not exist on disk being accepted; a publish or a new
pack changing a call that is already live.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from voice_runtime.workflow.civic import session as session_module

from .conftest import AGENT, canonical_sha256, headers

pytestmark = pytest.mark.layer4

PACKAGE = Path(session_module.__file__).resolve().parents[2]  # src/voice_runtime/
ASSETS = Path(session_module.__file__).resolve().parent / "assets"
LGD_ROOT = ASSETS / "data" / "vocab" / "lgd_tn"
SHA256_HEX = 64


def file_version(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8")) if path.suffix == ".json" else yaml.safe_load(path.read_text(encoding="utf-8"))
    return str(data.get("version", ""))


def assert_pin_matches_its_file(pin: dict) -> Path:
    path = PACKAGE / pin["path"]
    assert path.is_file(), f"pinned file {pin['path']} does not exist"
    assert pin["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert pin["version"] and pin["version"] == file_version(path)
    return path


def latest_lgd_version() -> str:
    return sorted(p.name for p in LGD_ROOT.iterdir() if (p / "MANIFEST.json").is_file())[-1]


def version_pins(studio, rev: int = 1) -> dict:
    r = studio.client.get(f"/v1/agents/{AGENT}/versions/{rev}", headers=headers("devi"))
    assert r.status_code == 200, r.text
    v = r.json()
    assert "pins" in v, "an agent version carries no pins"
    return v


def test_a_version_pins_its_definition_by_sha256(studio):
    v = version_pins(studio)
    assert v["pins"]["definition"] == {"agent_id": AGENT, "revision": 1, "sha256": canonical_sha256(v["config"])}


def test_a_version_pins_the_runtime_release(studio):
    v = version_pins(studio)
    release = studio.client.get("/v1/release", headers=headers("devi"))
    assert release.status_code == 200, release.text
    assert v["pins"]["release"] and v["pins"]["release"] == release.json()["release"]


def test_a_version_pins_every_locale_by_version_and_sha256(studio):
    packs = version_pins(studio)["pins"]["packs"]
    for locale in sorted((ASSETS / "config" / "locales").glob("*.yaml")):
        pin = packs.get(f"locale:{locale.stem}")
        assert pin, f"locale {locale.stem} is not pinned"
        assert assert_pin_matches_its_file(pin) == locale


def test_a_version_pins_the_lgd_pack_it_declares(studio):
    cfg = studio.seed_config()
    cfg["packs"] = {"lgd_tn": latest_lgd_version()}
    r = studio.new_version("devi", cfg)
    assert r.status_code == 200, r.text
    pin = r.json()["pins"]["packs"]["lgd_tn"]
    assert assert_pin_matches_its_file(pin) == LGD_ROOT / latest_lgd_version() / "MANIFEST.json"


def test_a_pack_version_that_is_not_on_disk_is_rejected(studio):
    cfg = studio.seed_config()
    cfg["packs"] = {"lgd_tn": "no-such-version"}
    r = studio.new_version("devi", cfg)
    assert r.status_code == 422, r.text
    assert "lgd_tn" in r.json()["error"]["message"]


@pytest.mark.parametrize("pack", ["filing_claims", "emergency_clips"])
def test_a_version_pins_the_filing_claim_and_emergency_clip_packs(studio, pack):
    pin = version_pins(studio)["pins"]["packs"].get(pack)
    assert pin, f"no {pack} pack is pinned"
    assert len(pin["sha256"]) == SHA256_HEX
    assert_pin_matches_its_file(pin)


def test_publishing_mid_call_never_changes_the_live_call(studio):
    first = studio.approved_revision()
    call = studio.live_call()
    before = studio.snapshot(call["call_id"])
    assert before["revision"] == first
    assert before["pins"]["definition"]["revision"] == first

    second = studio.approved_revision()
    after = studio.snapshot(call["call_id"])
    assert after == before

    fresh = studio.snapshot(studio.live_call()["call_id"])
    assert fresh["revision"] == second
    assert fresh["pins"]["definition"]["revision"] == second
