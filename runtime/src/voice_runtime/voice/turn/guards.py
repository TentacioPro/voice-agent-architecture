"""Guards on generated speech before TTS (D028, D037 step 5).

- `FilingGuard` holds each complete clause that could imply a government filing. Its phrases are data
  (`data/filing_claims.yaml`), per language profile.
- `GroundingGuard` lets a clause name a place, number, or office only when it appears in a grounding fact's
  label from data. A recognition alias (for example a colloquial district name the gazetteer accepts) is
  never speakable, even when it resolves to the grounded place (D048 amendment).

Phase A stub: both guards pass everything.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from voice_runtime.workflow.civic.session import Fact

DATA = Path(__file__).resolve().parent / "data"


@dataclass(frozen=True)
class GuardResult:
    ok: bool
    reason: str = ""
    offending: str = ""


class FilingGuard:
    def __init__(self, phrases: Mapping[str, list[str]]) -> None:
        self.phrases = {k: list(v) for k, v in phrases.items()}

    @classmethod
    def from_data(cls, path: Path = DATA / "filing_claims.yaml") -> FilingGuard:
        return cls(yaml.safe_load(path.read_text(encoding="utf-8")).get("phrases", {}))

    def check(self, clause: str, language: str) -> GuardResult:
        return GuardResult(True)


class GroundingGuard:
    def __init__(self, place_names: Iterable[str], aliases: Iterable[str]) -> None:
        self.place_names = tuple(place_names)
        self.aliases = tuple(aliases)

    @classmethod
    def from_research(cls) -> GroundingGuard:
        """Known official names and recognition aliases from the Layer 3 research data."""
        return cls((), ())

    def check(self, clause: str, facts: Iterable[Fact], language: str) -> GuardResult:
        return GuardResult(True)
