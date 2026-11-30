"""Prerecorded emergency guidance (D026): loaded from local files at prewarm, played with no network, ASR,
LLM, or live TTS. Keyed by Layer 3's `guidance_id` and the call's language profile.

Phase A stub: loads nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path


class EmergencyAudio:
    def __init__(self, clips: Mapping[tuple[str, str], bytes]) -> None:
        self.clips = dict(clips)

    @classmethod
    def load(cls, directory: Path) -> EmergencyAudio:
        """`<directory>/<language>/<guidance_id with / as __>.pcm`, read once into memory."""
        return cls({})

    def clip(self, guidance_id: str, language: str) -> bytes:
        return b""
