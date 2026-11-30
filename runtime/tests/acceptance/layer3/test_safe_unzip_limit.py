"""safe_unzip.py's total-size cap can be set per run, within a hard ceiling, and the run says so (D048).

The default cap stays 500 MB. A larger source (Aksharantar's Tamil zip expands to about 558 MB) needs
an explicit `--max-total-mb`, which is printed to stderr so the receipt can record it. Above the
ceiling of 1024 MB the run is refused. The checks lower the cap to keep the fixtures small.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.layer3

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "vocab" / "safe_unzip.py"
MB = 1024 * 1024


def run(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *map(str, args)], capture_output=True, text=True)


@pytest.fixture
def two_mb_zip(tmp_path: Path) -> Path:
    z = tmp_path / "two.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr("data.json", os.urandom(2 * MB))
    return z


def test_the_cap_applies_as_set(two_mb_zip: Path, tmp_path: Path):
    out = run(two_mb_zip, "--extract", tmp_path / "low", "--max-total-mb", "1")
    assert out.returncode == 1 and "over 1048576" in out.stderr
    assert not (tmp_path / "low").exists()


def test_a_cap_set_by_flag_is_announced(two_mb_zip: Path, tmp_path: Path):
    out = run(two_mb_zip, "--extract", tmp_path / "raw", "--max-total-mb", "3")
    assert out.returncode == 0, out.stderr
    assert "max total 3145728 bytes (--max-total-mb 3; default 524288000)" in out.stderr
    assert json.loads(out.stdout)[0]["bytes"] == 2 * MB


@pytest.mark.parametrize("value", ["0", "1025", "-5"])
def test_a_cap_outside_the_ceiling_is_refused(two_mb_zip: Path, tmp_path: Path, value: str):
    out = run(two_mb_zip, "--extract", tmp_path / "raw", "--max-total-mb", value)
    assert out.returncode != 0 and "between 1 and 1024" in out.stderr
    assert not (tmp_path / "raw").exists()


def test_without_the_flag_the_default_cap_stands(two_mb_zip: Path):
    out = run(two_mb_zip, "--list")
    assert out.returncode == 0 and json.loads(out.stdout)["max_total"] == 500 * MB
