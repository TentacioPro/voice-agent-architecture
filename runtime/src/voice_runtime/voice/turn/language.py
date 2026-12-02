"""The caller's language mix for one turn: Tamil, English, or Tanglish (romanized Tamil mixed with English).

The LLM's wording mirrors it; exact speech (templates) stays in the call's language profile. Any Tamil script
makes the turn Tamil. A Latin-script turn is Tanglish when it holds a romanized Tamil marker from the locale's
`language_markers`, English when it has two or more words, and otherwise the profile's language ("hmm" says
nothing). The markers are Layer 3's locale data (D050).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Literal

Mix = Literal["ta", "en", "tanglish"]
_TAMIL = re.compile(r"[஀-௿]")
_WORD = re.compile(r"[a-z][a-z\-']*")


def _markers(locale_cfg: Mapping[str, Any]) -> Mapping[str, Any]:
    return locale_cfg.get("language_markers") or {}


def markers_version(locale_cfg: Mapping[str, Any]) -> str:
    return str(_markers(locale_cfg).get("version", ""))


def detect_language(text: str, locale_cfg: Mapping[str, Any], default: Mix = "ta") -> Mix:
    if _TAMIL.search(text or ""):
        return "ta"
    words = _WORD.findall((text or "").lower())
    markers = _markers(locale_cfg)
    vocab, suffixes = set(markers.get("words") or ()), tuple(markers.get("suffixes") or ())
    if any(w in vocab or (suffixes and w.endswith(suffixes)) for w in words):
        return "tanglish"
    content = [w for w in words if len(w) > 1 and w.strip("hm") != ""]
    return "en" if len(content) >= 2 else default  # a filler or a single word is no evidence of a switch
