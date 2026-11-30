"""`init_env` prints each operator token once and stores only its hash. It writes no provider or LiveKit keys.

Studio uses the configured LiveKit server and mints no keys; provider keys come from the environment or a
secret store. Bugs caught: an operator token stored in plain text anywhere; a printed token whose hash is
not the one stored; `SARVAM_API_KEY` or LiveKit keys written to `.env.studio`.
"""

from __future__ import annotations

import hashlib
import re
import shutil

import pytest

from .test_security_baseline import INIT_ENV, env_values, run_init_env

pytestmark = pytest.mark.layer4

PRINTED_TOKEN = re.compile(r"\bnks_[A-Za-z0-9_-]{32,}\b")


@pytest.fixture
def init_tree(tmp_path):
    """A throwaway runtime/ tree holding a copy of init_env.py."""
    root = tmp_path / "runtime"
    (root / "scripts" / "studio").mkdir(parents=True)
    shutil.copy2(INIT_ENV, root / "scripts" / "studio" / "init_env.py")
    return root


def test_the_operator_token_is_printed_once_and_only_its_hash_is_stored(init_tree):
    r = run_init_env(init_tree)
    assert r.returncode == 0, r.stderr
    printed = PRINTED_TOKEN.findall(r.stdout)
    assert len(printed) == 1, f"expected one printed token, found {len(printed)}"
    token = printed[0]
    entries = env_values(init_tree / ".env.studio")["STUDIO_OPERATOR_TOKENS"].split(",")
    assert any(e.endswith(":" + hashlib.sha256(token.encode()).hexdigest()) for e in entries)
    for f in init_tree.rglob("*"):
        if f.is_file():
            assert token not in f.read_text(encoding="utf-8", errors="ignore"), f"{f.name} stores the token in plain text"


def test_env_studio_holds_no_provider_or_livekit_keys(init_tree):
    r = run_init_env(init_tree, SARVAM_API_KEY="sarvam-test-key-0000000000000000", LIVEKIT_API_KEY="lk_env",
                     LIVEKIT_API_SECRET="lk-env-secret-000000000000000000000000")
    assert r.returncode == 0, r.stderr
    written = (init_tree / ".env.studio").read_text(encoding="utf-8")
    keys = set(env_values(init_tree / ".env.studio"))
    assert not {k for k in keys if k.startswith(("SARVAM_", "LIVEKIT_"))}, f"provider or LiveKit keys written: {keys}"
    assert "sarvam-test-key" not in written and "lk-env-secret" not in written
