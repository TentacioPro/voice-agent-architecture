"""The download extractor's refusals (D048): run as the builder runs it, with `python -I`."""

from __future__ import annotations

import json
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.layer3

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "vocab" / "safe_unzip.py"


def run(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def make_zip(path: Path, members: dict[str, bytes], symlink: str | None = None) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "target")
    return path


def test_a_clean_zip_extracts_with_hashes(tmp_path: Path):
    z = make_zip(tmp_path / "ok.zip", {"a.xls": b"<?xml version='1.0'?><x/>"})
    out = run(z, "--extract", tmp_path / "raw")
    assert out.returncode == 0, out.stderr
    [m] = json.loads(out.stdout)
    assert m["file"] == "a.xls" and m["bytes"] == 25
    assert (tmp_path / "raw" / "a.xls").read_bytes() == b"<?xml version='1.0'?><x/>"


@pytest.mark.parametrize("name", ["../escape.xls", "/abs.xls", "C:/drive.xls", "..\\escape.xls", "CON.xls",
                                  "trailing.xls."])
def test_a_bad_member_path_refuses_the_whole_zip(tmp_path: Path, name: str):
    z = make_zip(tmp_path / "bad.zip", {"fine.xls": b"x", name: b"x"})
    out = run(z, "--extract", tmp_path / "raw")
    assert out.returncode == 1 and "refused" in out.stderr
    assert not (tmp_path / "raw").exists()


def test_a_symlink_member_refuses_the_whole_zip(tmp_path: Path):
    z = make_zip(tmp_path / "link.zip", {"fine.xls": b"x"}, symlink="link.xls")
    out = run(z, "--extract", tmp_path / "raw")
    assert out.returncode == 1 and "symlink" in out.stderr


def test_a_high_compression_ratio_refuses_the_zip(tmp_path: Path):
    z = make_zip(tmp_path / "bomb.zip", {"zeros.xls": b"\0" * 2_000_000})
    out = run(z, "--list")
    assert out.returncode == 1 and "100x" in out.stdout


def test_colons_need_the_explicit_flag(tmp_path: Path):
    z = make_zip(tmp_path / "lgd.zip", {"report2026:11:30.xls": b"x"})
    assert run(z, "--extract", tmp_path / "raw").returncode == 1
    out = run(z, "--extract", tmp_path / "raw", "--colons-to-dashes")
    assert out.returncode == 0, out.stderr
    [m] = json.loads(out.stdout)
    assert m == {"member": "report2026:11:30.xls", "file": "report2026-11-30.xls", "bytes": 1,
                 "sha256": m["sha256"]}


def test_extraction_refuses_a_non_empty_target(tmp_path: Path):
    z = make_zip(tmp_path / "ok.zip", {"a.xls": b"x"})
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "old").write_text("keep")
    out = run(z, "--extract", tmp_path / "raw")
    assert out.returncode == 1 and "not empty" in out.stderr
