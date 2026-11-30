"""A candidate pack may be pinned in the lab and staging. Production requires a reviewed pack.

The pack's status is read from its manifest. Bugs caught: production pinning a candidate LGD pack; the lab
or staging refusing one.
"""

from __future__ import annotations

import json
import subprocess
from importlib.metadata import version
from pathlib import Path

import pytest

from voice_runtime.workflow.civic import session as session_module

pytestmark = pytest.mark.layer4

LGD_ROOT = Path(session_module.__file__).resolve().parent / "assets" / "data" / "vocab" / "lgd_tn"
RUNTIME = Path(__file__).resolve().parents[3]


def latest() -> tuple[str, str]:
    v = sorted(p.name for p in LGD_ROOT.iterdir() if (p / "MANIFEST.json").is_file())[-1]
    return v, str(json.loads((LGD_ROOT / v / "MANIFEST.json").read_text(encoding="utf-8")).get("status", ""))


def clean_release() -> str:
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=RUNTIME, capture_output=True, text=True, check=True).stdout.strip()
    return f"{version('voice-agent-runtime')}+{sha}"


@pytest.mark.parametrize("stage", ["lab", "staging", "production"])
def test_candidate_packs_are_pinned_only_outside_production(make_studio, stage):
    v, status = latest()
    s = make_studio(STUDIO_STAGE=stage, VOICE_RUNTIME_RELEASE=clean_release())
    cfg = s.seed_config()
    cfg["packs"] = {"lgd_tn": v}
    r = s.new_version("devi", cfg)
    if stage == "production" and status.startswith("candidate"):
        assert r.status_code == 422, r.text
        assert "reviewed" in r.json()["error"]["message"]
    else:
        assert r.status_code == 200, r.text
        assert r.json()["pins"]["packs"]["lgd_tn"]["status"] == status
