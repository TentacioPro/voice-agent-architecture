"""Prerecorded emergency guidance (D026, D050): loaded from local files at prewarm, played with no network, ASR,
LLM, or live TTS. Keyed by Layer 3's `guidance_id` and the call's language profile.

A release pins every clip with a version and SHA-256, and refuses to load if any clip the locale's emergency
rules need is missing or does not match, and a release outside the lab refuses any clip not marked `reviewed`
(the lab-only placeholders). Each clip's wording is the approved `emergency.hold` template.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from voice_runtime.voice.definition import ReleaseRefused, RuntimeRelease


def _key_file(guidance_id: str) -> str:
    return guidance_id.replace("/", "__") + ".pcm"


class EmergencyAudio:
    def __init__(self, clips: Mapping[tuple[str, str], bytes]) -> None:
        self.clips = dict(clips)

    @classmethod
    def load(cls, directory: Path) -> EmergencyAudio:
        """`<directory>/<language>/<guidance_id with / as __>.pcm`, read once into memory."""
        clips = {}
        for path in Path(directory).glob("*/*.pcm"):
            clips[(path.stem.replace("__", "/"), path.parent.name)] = path.read_bytes()
        return cls(clips)

    @classmethod
    def for_release(cls, release: RuntimeRelease, directory: Path, required: Iterable[tuple[str, str]]) -> EmergencyAudio:
        """The release's pinned clips, checked at startup. Raises `ReleaseRefused` on a missing or altered clip."""
        pinned = {(c.guidance_id, c.language): c for c in release.emergency_clips}
        clips: dict[tuple[str, str], bytes] = {}
        problems = []
        for gid, lang in sorted(set(required)):
            ref = pinned.get((gid, lang))
            path = Path(directory) / ref.file if ref else None
            if ref is None or path is None or not path.is_file():
                problems.append(f"missing emergency clip {gid} [{lang}]")
                continue
            if ref.status != "reviewed" and release.stage != "lab":
                problems.append(f"{release.stage} release refuses lab-only emergency clip {gid} [{lang}]")
                continue
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != ref.sha256:
                problems.append(f"sha256 mismatch for emergency clip {gid} [{lang}]")
                continue
            clips[(gid, lang)] = data
        if problems:
            raise ReleaseRefused(f"release {release.id} refused: " + "; ".join(problems))
        return cls(clips)

    def clip(self, guidance_id: str, language: str) -> bytes:
        return self.clips[(guidance_id, language)]


def required_clips(locale_cfg: Mapping[str, Any], languages: Iterable[str]) -> set[tuple[str, str]]:
    """Every (guidance_id, language) the locale's emergency rules can trigger."""
    ids = {r.get("guidance_id") or f"guidance/{r.get('code', 'P0_EMERGENCY')}" for r in locale_cfg.get("emergency_rules", [])}
    return {(gid, lang) for gid in ids for lang in languages}
