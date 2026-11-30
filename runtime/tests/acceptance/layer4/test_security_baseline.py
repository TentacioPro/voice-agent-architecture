"""Security baseline for the Studio (D031, E017).

Bugs caught: every caller behind a proxy sharing one rate-limit bucket; a spoofed forwarded header
escaping the limit; a limiter that grows without bound or forgets a limited caller under a flood;
`init_env` touching `.env` or writing anything besides `.env.studio`; tokens copied from an existing file
or the environment, or printed; caller tokens that can publish data or any source besides the microphone;
importing the API creating a database relative to the working directory.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from voice_runtime.studio_platform.studio.grants import ALLOWED_RPC_METHODS
from voice_runtime.studio_platform.studio.ratelimit import RateLimiter

from .conftest import AGENT, headers, jwt_claims

pytestmark = pytest.mark.layer4

RUNTIME = Path(__file__).resolve().parents[3]
RPC_CALL = re.compile(r"performRpc\(\{[^}]*?method:\s*[\"']([^\"']+)[\"']")
RPC_REGISTER = re.compile(r"register_rpc_method\(\s*[\"']([^\"']+)[\"']")
INIT_ENV = RUNTIME / "scripts" / "studio" / "init_env.py"
PROXY = "testclient"  # the peer address Starlette's TestClient reports


def public_call(studio, forwarded: str | None = None):
    h = {"X-Forwarded-For": forwarded} if forwarded else {}
    return studio.client.post("/v1/public/calls", headers=h, json={"agent_id": AGENT, "test": False})


def test_callers_behind_a_trusted_proxy_get_their_own_limit(make_studio):
    s = make_studio(STUDIO_TRUSTED_PROXIES=PROXY, PUBLIC_CALLS_PER_10MIN="2")
    s.approved_revision()
    assert [public_call(s, "203.0.113.5").status_code for _ in range(3)] == [200, 200, 429]
    assert public_call(s, "203.0.113.9").status_code == 200


def test_a_forwarded_header_from_an_untrusted_peer_is_ignored(make_studio):
    s = make_studio(PUBLIC_CALLS_PER_10MIN="2")
    s.approved_revision()
    codes = [public_call(s, f"198.51.100.{i}").status_code for i in range(3)]
    assert codes == [200, 200, 429]


def test_the_rate_limit_is_bounded_and_keeps_limiting_under_a_flood():
    clock = [1000.0]
    rl = RateLimiter(limit=2, window_s=600, max_keys=100, clock=lambda: clock[0])
    assert rl.hit("caller") and rl.hit("caller") and not rl.hit("caller")
    for i in range(5000):
        rl.hit(f"flood-{i}")
    assert len(rl) <= 100
    assert not rl.hit("caller"), "a flood of new keys reset a limited caller"


def test_the_public_call_route_uses_a_bounded_limiter(studio):
    limiter = getattr(studio.app, "public_call_limiter", None)
    assert isinstance(limiter, RateLimiter), "the public call route has no bounded limiter"
    assert limiter.max_keys > 0


@pytest.fixture
def init_tree(tmp_path):
    """A throwaway runtime/ tree holding a copy of init_env.py and an existing .env."""
    root = tmp_path / "runtime"
    (root / "scripts" / "studio").mkdir(parents=True)
    shutil.copy2(INIT_ENV, root / "scripts" / "studio" / "init_env.py")
    existing = root / ".env"
    existing.write_text("LIVEKIT_API_SECRET=existing-livekit-secret-0000000000000000\n"
                        "STUDIO_SERVICE_TOKEN=existing-service-token-000000000000000000\n", encoding="utf-8")
    return root


def run_init_env(root: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    full = {k: v for k, v in os.environ.items() if not k.startswith(("STUDIO_", "LIVEKIT_"))}
    full.update(env)
    return subprocess.run([sys.executable, "-I", str(root / "scripts" / "studio" / "init_env.py"), *args],
                          cwd=root, env=full, capture_output=True, text=True, timeout=30)


def files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def env_values(path: Path) -> dict[str, str]:
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if "=" in ln and not ln.startswith("#")]
    return dict(ln.split("=", 1) for ln in lines)


@pytest.mark.parametrize("args", [(), ("--force",)])
def test_init_env_writes_only_env_studio(init_tree, args):
    before_files, before_env = files(init_tree), (init_tree / ".env").read_bytes()
    r = run_init_env(init_tree, *args)
    assert r.returncode == 0, r.stderr
    assert files(init_tree) - before_files == {".env.studio"}
    assert (init_tree / ".env").read_bytes() == before_env


def test_init_env_mints_fresh_tokens_and_never_copies_or_prints_them(init_tree):
    copied = {"STUDIO_SERVICE_TOKEN": "env-service-token-00000000000000000000000",
              "STUDIO_OPERATOR_TOKENS": "admin:" + "0" * 64}
    first = run_init_env(init_tree, **copied)
    assert first.returncode == 0, first.stderr
    one = env_values(init_tree / ".env.studio")
    second = run_init_env(init_tree, "--force")
    assert second.returncode == 0, second.stderr
    two = env_values(init_tree / ".env.studio")

    existing = set(env_values(init_tree / ".env").values()) | set(copied.values())
    for values in (one, two):
        assert len(values["STUDIO_SERVICE_TOKEN"]) >= 32
        assert values["STUDIO_SERVICE_TOKEN"] not in existing
        assert values["STUDIO_OPERATOR_TOKENS"] not in existing
    assert one["STUDIO_SERVICE_TOKEN"] != two["STUDIO_SERVICE_TOKEN"]
    assert one["STUDIO_OPERATOR_TOKENS"] != two["STUDIO_OPERATOR_TOKENS"]
    for out, values in ((first.stdout + first.stderr, one), (second.stdout + second.stderr, two)):
        for value in values.values():
            assert len(value) < 16 or value not in out, "init_env printed a value it wrote"


def test_studio_caller_tokens_publish_only_microphone_media(studio):
    """Microphone audio plus data for the on-screen buttons' RPC; no camera, no screen share (owner, 2026-11-30)."""
    studio.approved_revision()
    public = public_call(studio)
    assert public.status_code == 200, public.text
    test = studio.client.post("/v1/calls", headers=headers("devi"), json={"agent_id": AGENT, "test": True})
    assert test.status_code == 200, test.text
    for out in (public.json(), test.json()):
        video = jwt_claims(out["token"])["video"]
        assert video.get("canPublishSources") == ["microphone"]
        assert video.get("canPublishData") is True


def test_only_allowed_rpc_methods_are_called_or_registered():
    """The Studio pages call, and the workers register, only the allowed RPC methods. The worker binds each
    call to the current revision (Layer 2)."""
    allowed = ALLOWED_RPC_METHODS
    called = {m for f in (RUNTIME / "studio" / "assets").glob("*.js")
              for m in RPC_CALL.findall(f.read_text(encoding="utf-8"))}
    registered = {m for f in (RUNTIME / "src" / "voice_runtime" / "voice").rglob("*.py")
                  for m in RPC_REGISTER.findall(f.read_text(encoding="utf-8"))}
    assert called and registered, "no RPC method found to check"
    assert called <= allowed, f"the Studio calls unlisted RPC methods {called - allowed}"
    assert registered <= allowed, f"a worker registers unlisted RPC methods {registered - allowed}"


def test_importing_the_api_creates_no_files(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("STUDIO_")}
    r = subprocess.run([sys.executable, "-c", "import voice_runtime.studio_platform.studio.app"],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not list(tmp_path.rglob("*")), f"import created {sorted(p.name for p in tmp_path.rglob('*'))}"


def test_service_and_operator_tokens_are_distinct(init_tree):
    assert run_init_env(init_tree).returncode == 0
    values = env_values(init_tree / ".env.studio")
    service_hash = hashlib.sha256(values["STUDIO_SERVICE_TOKEN"].encode()).hexdigest()
    assert service_hash not in values["STUDIO_OPERATOR_TOKENS"]
