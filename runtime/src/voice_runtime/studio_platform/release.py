"""The runtime release ID: `<package version>+<git sha>`, set at build time.

A build passes `VOICE_RUNTIME_RELEASE` (see the Dockerfile). Without it, a checkout derives the ID from git and
marks an uncommitted tree `.dirty`. Staging and production refuse a dirty or unknown build; the lab accepts it.

    python -m voice_runtime.studio_platform.release   # prints the ID for `docker build --build-arg`
"""

from __future__ import annotations

import os
import re
import subprocess
from functools import cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

PACKAGE = "voice-agent-runtime"
STAGES = ("lab", "staging", "production")
_CLEAN = re.compile(r"^[0-9A-Za-z.\-]+\+[0-9a-f]{40}$")


class ReleaseRefused(RuntimeError):
    """This build may not serve calls at this stage."""


def package_version() -> str:
    try:
        return version(PACKAGE)
    except PackageNotFoundError:
        return "0+unknown"


@cache
def _git_state() -> tuple[str, bool]:
    here = Path(__file__).resolve().parent
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=here, capture_output=True, text=True, check=True, timeout=10).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=here, capture_output=True, text=True,
                                    check=True, timeout=10).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return "unknown", True
    return sha, dirty


def current_release() -> str:
    built = os.environ.get("VOICE_RUNTIME_RELEASE", "").strip()
    if built:
        return built
    sha, dirty = _git_state()
    return f"{package_version()}+{sha}" + (".dirty" if dirty else "")


def stage() -> str:
    s = os.environ.get("STUDIO_STAGE", "lab").strip() or "lab"
    if s not in STAGES:
        raise ReleaseRefused(f"unknown stage {s!r}; expected one of {STAGES}")
    return s


def check_releasable(stage_name: str, release: str) -> None:
    """Staging and production serve only a build made from a committed tree."""
    if stage_name == "lab":
        return
    if not _CLEAN.match(release or ""):
        raise ReleaseRefused(f"{stage_name} refuses release {release!r}: it needs <version>+<40-char git sha> from committed code")


if __name__ == "__main__":
    print(current_release())
