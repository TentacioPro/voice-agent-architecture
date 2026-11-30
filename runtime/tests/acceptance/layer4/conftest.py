"""Shared fixtures for the Layer 4 acceptance checks. No lab, providers, or network.

Each check gets a fresh Studio API on its own SQLite file, five people with fixed roles, and a fake
eval runner whose per-case outcomes the check chooses. Tokens are `<subject>:<role>[+<role>]:<sha256>`.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import importlib
import json
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

REQUIRED_SUITES = ("emergency", "filing_claims", "grounding", "consent", "correction")
ZERO_FAILURE_SUITES = ("emergency", "filing_claims")

PEOPLE = {
    "asha": ("creator", "publisher"),
    "ravi": ("publisher",),
    "devi": ("creator",),
    "meena": ("reviewer",),
    "kumar": ("operations",),
}
SERVICE_TOKEN = "svc-" + "s" * 40
AGENT = "civic-grievance"


def token(person: str) -> str:
    return f"tok-{person}-" + "x" * 24


def headers(person: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(person)}"}


def token_env(people: dict[str, tuple[str, ...]] = PEOPLE) -> str:
    return ",".join(f"{p}:{'+'.join(r)}:{hashlib.sha256(token(p).encode()).hexdigest()}" for p, r in people.items())


def jwt_claims(jwt: str) -> dict[str, Any]:
    body = jwt.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def canonical_sha256(config: dict[str, Any]) -> str:
    raw = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


class Studio:
    """A fresh Studio API with helpers that go through its HTTP routes."""

    def __init__(self, module: Any, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        self.app, self.client, self.mp = module, client, monkeypatch
        self.outcomes: dict[str, list[bool]] = {}

    def seed_config(self) -> dict[str, Any]:
        from voice_runtime.studio_platform.studio.seed import SEED_AGENTS

        cfg = copy.deepcopy(next(a for a in SEED_AGENTS if a["id"] == AGENT)["config"])
        cfg["eval_suites"] = list(REQUIRED_SUITES)
        return cfg

    def new_version(self, person: str, config: dict[str, Any] | None = None, note: str = "") -> Any:
        return self.client.post(f"/v1/agents/{AGENT}/versions", headers=headers(person),
                                json={"config": config or self.seed_config(), "note": note})

    def revision(self, person: str, config: dict[str, Any] | None = None) -> int:
        r = self.new_version(person, config)
        assert r.status_code == 200, r.text
        return r.json()["revision"]

    def fake_runner(self, outcomes: dict[str, list[bool]]) -> None:
        """Make the eval runner report these per-case outcomes, by suite."""
        from voice_runtime.studio_platform.evals import runner

        async def run_suite(cfg: dict[str, Any], suite: str, repeat: int = 1, *args: Any, **kwargs: Any) -> dict[str, Any]:
            results = outcomes.get(suite, [True] * 20)
            cases = [{"id": f"{suite}-{i:02d}", "passed": ok, "failures": [] if ok else ["expected outcome not met"]}
                     for i, ok in enumerate(results)]
            passed = sum(results)
            return {"suite": suite, "cases": cases, "scored": len(results), "skipped": 0,
                    "passed": passed, "failed": len(results) - passed, "pass_rate": passed / len(results)}

        self.mp.setattr(runner, "run_suite", run_suite)

    def run_suites(self, person: str, revision: int, outcomes: dict[str, list[bool]] | None = None) -> list[dict[str, Any]]:
        self.fake_runner(outcomes or {})
        runs = []
        for suite in REQUIRED_SUITES:
            r = self.client.post("/v1/evals/run", headers=headers(person),
                                 json={"agent_id": AGENT, "revision": revision, "suite": suite})
            assert r.status_code == 200, r.text
            runs.append(self.wait_eval(person, r.json()["run_id"]))
        return runs

    def wait_eval(self, person: str, run_id: str, timeout_s: float = 5.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            r = self.client.get(f"/v1/evals/{run_id}", headers=headers(person))
            if r.json().get("status") != "running":
                return r.json()
            time.sleep(0.02)
        raise AssertionError(f"eval run {run_id} did not finish")

    def publish(self, person: str, revision: int) -> Any:
        return self.client.post(f"/v1/agents/{AGENT}/publish", headers=headers(person), json={"revision": revision})

    def approved_revision(self, author: str = "devi", publisher: str = "ravi") -> int:
        """Create a revision, pass every suite, and publish it with a separate publisher."""
        rev = self.revision(author)
        self.run_suites(author, rev)
        p = self.publish(publisher, rev)
        assert p.status_code == 200, p.text
        return rev

    def live_call(self) -> dict[str, Any]:
        r = self.client.post("/v1/public/calls", json={"agent_id": AGENT, "test": False})
        assert r.status_code == 200, r.text
        return r.json()

    def snapshot(self, call_id: str) -> dict[str, Any]:
        r = self.client.get(f"/internal/calls/{call_id}/snapshot", headers={"Authorization": f"Bearer {SERVICE_TOKEN}"})
        assert r.status_code == 200, r.text
        return r.json()

    def ingest(self, call_id: str, events: list[dict[str, Any]]) -> Any:
        return self.client.post(f"/internal/calls/{call_id}/events", headers={"Authorization": f"Bearer {SERVICE_TOKEN}"},
                                json={"events": events})

    def audit(self, person: str = "kumar") -> list[dict[str, Any]]:
        r = self.client.get("/v1/audit", headers=headers(person))
        assert r.status_code == 200, r.text
        return r.json()["items"]


@pytest.fixture
def studio_env(tmp_path, monkeypatch) -> Callable[..., None]:
    def apply(**extra: str) -> None:
        env = {
            "STUDIO_DB_PATH": str(tmp_path / "studio.db"),
            "STUDIO_SERVICE_TOKEN": SERVICE_TOKEN,
            "STUDIO_OPERATOR_TOKENS": token_env(),
            "LIVEKIT_API_KEY": "lk_test",
            "LIVEKIT_API_SECRET": "t" * 40,
            "STUDIO_PUBLIC_AGENTS": AGENT,
            "PUBLIC_CALLS_PER_10MIN": "100",
        }
        env.update(extra)
        for k in ("STUDIO_TRUSTED_PROXIES", "STUDIO_DRAFT_DB_PATH"):
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)

    return apply


@pytest.fixture
def make_studio(studio_env, monkeypatch) -> Callable[..., Studio]:
    def make(**extra: str) -> Studio:
        studio_env(**extra)
        from voice_runtime.studio_platform.studio import app as module

        module = importlib.reload(module)
        return Studio(module, TestClient(module.app), monkeypatch)

    return make


@pytest.fixture
def studio(make_studio) -> Studio:
    return make_studio()
