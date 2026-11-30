"""Guards on generated speech before TTS (D028, D037 step 5).

- `FilingGuard` holds each complete clause that could imply a government filing. Its phrases are versioned data
  (`data/filing_claims.yaml`) and every language profile's list applies to every clause, since a Tanglish
  reply can carry an English or a Tamil claim.
- `GroundingGuard` lets a clause name a place or a number only when it appears in a grounding fact. Place
  mentions are found with the research gazetteer's official names and aliases. A recognition alias (a colloquial
  name the gazetteer accepts, such as "Kovai") is never speakable, even when it resolves to the grounded place
  (D048 amendment). Office names are not detected yet.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from voice_runtime.workflow.civic.research import find_phrase, load_research, tokens
from voice_runtime.workflow.civic.session import Fact, prompts

DATA = Path(__file__).resolve().parent / "data"
_DIGITS = re.compile(r"\d+")


@dataclass(frozen=True)
class GuardResult:
    ok: bool
    reason: str = ""
    offending: str = ""


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text or "").casefold().split())


class FilingGuard:
    def __init__(self, phrases: Mapping[str, list[str]], version: str = "") -> None:
        self.phrases = {k: list(v) for k, v in phrases.items()}
        self.version = version
        self._all = sorted({_norm(p) for v in self.phrases.values() for p in v}, key=len, reverse=True)

    @classmethod
    def from_data(cls, path: Path = DATA / "filing_claims.yaml") -> FilingGuard:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(raw.get("phrases", {}), str(raw.get("version", "")))

    def check(self, clause: str, language: str) -> GuardResult:
        text = _norm(clause)
        hit = next((p for p in self._all if p and p in text), None)
        return GuardResult(False, "filing_claim", hit) if hit else GuardResult(True)


class GroundingGuard:
    def __init__(self, place_names: Iterable[str], aliases: Iterable[str]) -> None:
        self.place_names = tuple(dict.fromkeys(place_names))
        official = {_norm(n) for n in self.place_names}
        self.aliases = tuple(a for a in dict.fromkeys(aliases) if _norm(a) not in official)
        entries = [(tokens(n), n, True) for n in self.place_names] + [(tokens(a), a, False) for a in self.aliases]
        self._entries = sorted((e for e in entries if e[0]), key=lambda e: -len(e[0]))

    @classmethod
    def from_research(cls) -> GroundingGuard:
        return _research_guard()

    def check(self, clause: str, facts: Iterable[Fact], language: str) -> GuardResult:
        grounded = [f for f in facts if f.grounding]
        spoken = [tokens(str(v)) for f in grounded for v in (f.value, *f.labels.values()) if v]
        toks = tokens(clause)
        for phrase, name, is_official in self._entries:
            if find_phrase(phrase, toks) is None:
                continue
            if not is_official:
                return GuardResult(False, "alias", name)
            if not any(find_phrase(phrase, s) is not None for s in spoken):
                return GuardResult(False, "unlisted_place", name)
        known = {d for f in grounded for v in (f.value, *f.labels.values()) for d in _DIGITS.findall(str(v))}
        for number in _DIGITS.findall(clause):
            if number not in known:
                return GuardResult(False, "unlisted_number", number)
        return GuardResult(True)


@cache
def _research_guard() -> GroundingGuard:
    router = load_research().router
    names: list[str] = []
    aliases: list[str] = []
    for d in router.districts:
        names.append(d["name"])
        aliases += [a for a in d.get("aliases", []) if not a.lower().startswith("ward ")]
    for row in router.channel_by_id.values():
        if row.get("place_name"):
            names.append(row["place_name"])
    labels = prompts()["labels"]
    names += [v for v in labels.get("districts", {}).values() if v]
    return GroundingGuard(names, aliases)
