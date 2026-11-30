"""The caller's language mix for one turn: Tamil, English, or Tanglish (romanized Tamil mixed with English).

The LLM's wording mirrors it; exact speech (templates) stays in the call's language profile. Any Tamil script
makes the turn Tamil. A Latin-script turn is Tanglish when it holds a romanized Tamil marker from
`data/language_markers.yaml`, English when it has two or more words, and otherwise the profile's language
("hmm" says nothing). The markers belong in the locale data once Layer 3 takes this.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml

Mix = Literal["ta", "en", "tanglish"]
MARKERS = Path(__file__).resolve().parent / "data" / "language_markers.yaml"
_TAMIL = re.compile(r"[஀-௿]")
_WORD = re.compile(r"[a-z][a-z\-']*")


@cache
def _markers() -> tuple[frozenset[str], tuple[str, ...], str]:
    raw = yaml.safe_load(MARKERS.read_text(encoding="utf-8"))
    return frozenset(raw.get("words", [])), tuple(raw.get("suffixes", [])), str(raw.get("version", ""))


def markers_version() -> str:
    return _markers()[2]


def detect_language(text: str, locale_cfg: Mapping[str, Any], default: Mix = "ta") -> Mix:
    if _TAMIL.search(text or ""):
        return "ta"
    words = _WORD.findall((text or "").lower())
    vocab, suffixes, _ = _markers()
    if any(w in vocab or w.endswith(suffixes) for w in words):
        return "tanglish"
    content = [w for w in words if len(w) > 1 and w.strip("hm") != ""]
    return "en" if len(content) >= 2 else default  # a filler or a single word is no evidence of a switch
