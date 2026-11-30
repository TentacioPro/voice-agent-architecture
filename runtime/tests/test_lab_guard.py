"""The lab refuses to start while another LiveKit stack runs on this host (D051), naming it and how to stop it.

Bugs caught: the four-room case ran beside another project's LiveKit server and failed only then (E026); the
script started anyway and the result could not be told apart from a real regression. No Docker is needed: the
guard is fed `docker ps` rows.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.layer1

GUARD = Path(__file__).resolve().parents[1] / "scripts" / "lab-guard.ps1"
SHELL = shutil.which("pwsh") or shutil.which("powershell")


def conflict(rows: list[str]) -> str:
    if SHELL is None:
        pytest.fail("PowerShell is required to check the lab guard")
    literal = ", ".join("'" + r.replace("'", "''") + "'" for r in rows) or "@()"
    script = f". '{GUARD}'; $rows = @({literal}) | ForEach-Object {{ $_ -replace '\\|', \"`t\" }}; " \
             "$m = Get-LabConflict -Rows $rows; if ($m) { $m } else { 'NONE' }"
    out = subprocess.run([SHELL, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_another_livekit_stack_is_refused_by_name_with_its_stop_command():
    msg = conflict(["nammakural-studio-livekit-1|livekit/livekit-server:v1.9.4|nammakural-studio",
                    "nammakural-studio-api-1|nammakural-studio-api|nammakural-studio"])
    assert msg != "NONE", "the lab would start beside another LiveKit stack"
    assert "nammakural-studio" in msg and "nammakural-studio-livekit-1" in msg
    assert "docker compose -p nammakural-studio stop" in msg


def test_a_livekit_container_outside_compose_is_refused_with_docker_stop():
    msg = conflict(["my-livekit|livekit/livekit-server:latest|"])
    assert "my-livekit" in msg and "docker stop my-livekit" in msg


def test_the_labs_own_stale_stack_is_still_refused():
    assert "docker compose -p voice-layer12 down" in conflict(["voice-layer12-livekit-1|livekit/livekit-server:v1.9.4|voice-layer12"])


def test_unrelated_containers_do_not_block_the_lab():
    assert conflict(["postgres-1|postgres:16|db", "nammakural-studio-api-1|nammakural-studio-api|nammakural-studio"]) == "NONE"
    assert conflict([]) == "NONE"
