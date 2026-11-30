"""What an agent version pins: its definition, the runtime release, and every data pack by version and sha256.

Pins are computed once, when a revision is created, and copied to each call at call start, so a later
publish, rollback, or pack update never reaches a live call (D023, D045, D046). Each pack pin names the file
it was read from (relative to `src/voice_runtime/`); its version is that file's own `version` field.

Packs, by owner:
- `locale:<name>`   every Layer 3 locale file, always pinned.
- `lgd_tn`          the Layer 3 LGD vocabulary pack, pinned when the definition declares `packs: {lgd_tn: <version>}`.
- `filing_claims`   Layer 2's filing-claim guard phrases, pinned when the file exists.
- `emergency_clips` Layer 2's release manifest listing the prerecorded clips, pinned when the file exists.
A candidate pack may be pinned in the lab and staging. Production requires a reviewed pack.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

PACKAGE = Path(__file__).resolve().parents[1]  # src/voice_runtime/
LOCALES = PACKAGE / "workflow" / "civic" / "assets" / "config" / "locales"
DECLARABLE = {"lgd_tn": PACKAGE / "workflow" / "civic" / "assets" / "data" / "vocab" / "lgd_tn"}
FILING_CLAIMS = PACKAGE / "voice" / "turn" / "data" / "filing_claims.yaml"
DEFAULT_RELEASE_MANIFEST = PACKAGE / "voice" / "data" / "release.lab.yaml"
REQUIRED_OUTSIDE_LAB = ("filing_claims", "emergency_clips")


class PackError(ValueError):
    """A declared pack that cannot be pinned."""


def canonical_sha256(config: Mapping[str, Any]) -> str:
    raw = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _read(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    data = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    return data if isinstance(data, dict) else {}


def pack_pin(path: Path) -> dict[str, Any]:
    data = _read(path)
    pin = {"path": path.relative_to(PACKAGE).as_posix(), "version": str(data.get("version", "")),
           "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    status = data.get("status") or data.get("review")
    if status:
        pin["status"] = str(status)
    return pin


def release_manifest() -> Path:
    configured = os.environ.get("VOICE_RELEASE_MANIFEST", "").strip()
    return Path(configured) if configured else DEFAULT_RELEASE_MANIFEST


def declared_pack_path(name: str, version: str) -> Path:
    root = DECLARABLE.get(name)
    if root is None:
        raise PackError(f"pack {name} is not a declarable pack; known: {sorted(DECLARABLE)}")
    path = root / str(version) / "MANIFEST.json"
    if "/" in str(version) or "\\" in str(version) or not path.is_file():
        raise PackError(f"pack {name} has no version {version!r} on disk")
    return path


def pack_problems(packs: Mapping[str, Any], stage: str) -> list[str]:
    """Why a definition's declared packs cannot be pinned at this stage; empty when they can."""
    problems = []
    for name, version in (packs or {}).items():
        try:
            pin = pack_pin(declared_pack_path(name, version))
        except PackError as e:
            problems.append(str(e))
            continue
        if stage == "production" and str(pin.get("status", "")).startswith("candidate"):
            problems.append(f"pack {name}@{version} is a candidate; production pins only a reviewed pack")
    return problems


def compute_pins(agent_id: str, revision: int, config: Mapping[str, Any], release: str) -> dict[str, Any]:
    packs: dict[str, Any] = {f"locale:{p.stem}": pack_pin(p) for p in sorted(LOCALES.glob("*.yaml"))}
    for name, version in sorted((config.get("packs") or {}).items()):
        packs[name] = pack_pin(declared_pack_path(name, version))
    if FILING_CLAIMS.is_file():
        packs["filing_claims"] = pack_pin(FILING_CLAIMS)
    manifest = release_manifest()
    if manifest.is_file() and manifest.resolve().is_relative_to(PACKAGE):
        packs["emergency_clips"] = pack_pin(manifest)
    return {"definition": {"agent_id": agent_id, "revision": revision, "sha256": canonical_sha256(config)},
            "release": release, "packs": packs}
