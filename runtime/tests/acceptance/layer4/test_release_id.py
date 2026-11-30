"""The runtime release ID is the package version plus the git SHA, set at build time.

Staging and production refuse a build made from uncommitted code. The expected version and SHA are read from
the package metadata and git, never as literals. Bugs caught: a release with no SHA; a dirty tree not marked;
a build-time ID ignored; staging or production serving a dirty or unknown build.
"""

from __future__ import annotations

import subprocess
from importlib.metadata import version
from pathlib import Path

import pytest

from voice_runtime.studio_platform.release import ReleaseRefused, check_releasable, current_release

from .conftest import AGENT

pytestmark = pytest.mark.layer4

RUNTIME = Path(__file__).resolve().parents[3]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=RUNTIME, capture_output=True, text=True, check=True).stdout.strip()


def test_the_release_is_the_package_version_and_the_git_sha(monkeypatch):
    monkeypatch.delenv("VOICE_RUNTIME_RELEASE", raising=False)
    expected = f"{version('voice-agent-runtime')}+{git('rev-parse', 'HEAD')}"
    if git("status", "--porcelain"):
        expected += ".dirty"
    assert current_release() == expected


def test_a_build_time_release_id_wins(monkeypatch):
    sha = git("rev-parse", "HEAD")
    monkeypatch.setenv("VOICE_RUNTIME_RELEASE", f"{version('voice-agent-runtime')}+{sha}")
    assert current_release() == f"{version('voice-agent-runtime')}+{sha}"


@pytest.mark.parametrize("stage", ["staging", "production"])
def test_staging_and_production_refuse_uncommitted_or_unknown_builds(stage):
    sha = git("rev-parse", "HEAD")
    v = version("voice-agent-runtime")
    for bad in (f"{v}+{sha}.dirty", f"{v}+unknown", "", v):
        with pytest.raises(ReleaseRefused):
            check_releasable(stage, bad)
    check_releasable(stage, f"{v}+{sha}")


def test_the_lab_accepts_a_dirty_build():
    check_releasable("lab", f"{version('voice-agent-runtime')}+{git('rev-parse', 'HEAD')}.dirty")


def test_a_staging_api_on_a_dirty_build_takes_no_calls(make_studio):
    dirty = f"{version('voice-agent-runtime')}+{git('rev-parse', 'HEAD')}.dirty"
    s = make_studio(STUDIO_STAGE="staging", VOICE_RUNTIME_RELEASE=dirty)
    ready = s.client.get("/readyz")
    assert ready.status_code == 503 and ready.json()["checks"]["release_committed"] is False
    r = s.client.post("/v1/public/calls", json={"agent_id": AGENT, "test": False})
    assert r.status_code == 503, r.text
    assert r.json()["error"]["code"] == "release_refused"
