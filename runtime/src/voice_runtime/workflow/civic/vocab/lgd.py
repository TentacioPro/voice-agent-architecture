"""LGD jurisdiction lookups over a verified pack (D048).

`phonetic_key` folds common romanization variants of Tamil names (Thiru/Tiru, oo/u, doubled
consonants) so a spoken spelling meets the official one. It is deliberately small: a name that
differs by more than these rules does not match, and a name shared by several places is ambiguous.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .pack import Pack

_LATIN = re.compile(r"[a-z]+")
_DIGRAPHS = (("th", "t"), ("dh", "d"), ("zh", "l"), ("sh", "s"), ("ph", "p"), ("kh", "k"), ("bh", "b"),
             ("gh", "g"), ("w", "v"), ("oo", "u"), ("ee", "i"), ("aa", "a"))
_DOUBLE = re.compile(r"([a-z])\1+")


def phonetic_key(text: str) -> str:
    """Romanized key, rule phonetic_key_v1: lowercase Latin words with variant spellings folded."""
    words = _LATIN.findall(unicodedata.normalize("NFKD", text or "").casefold())
    out = []
    for w in words:
        for a, b in _DIGRAPHS:
            w = w.replace(a, b)
        out.append(_DOUBLE.sub(r"\1", w))
    return " ".join(out)


@dataclass(frozen=True)
class LgdMatch:
    """One LGD entity the caller's words name, with the local body that has jurisdiction over it."""

    entry_id: str
    kind: str
    lgd_code: str
    name: str
    district: str
    local_body_lgd: str | None
    local_body_kind: str | None
    local_body_name: str | None


@dataclass(frozen=True)
class Resolution:
    status: str  # matched | ambiguous | none
    matches: tuple[LgdMatch, ...] = ()


class LgdIndex:
    """Name -> LGD entities for one pinned pack."""

    def __init__(self, pack: Pack) -> None:
        self.pack = pack

    @property
    def ref(self) -> str:
        return self.pack.ref

    def resolve(self, name: str, district: str | None = None) -> Resolution:
        """Every LGD entity a spoken or written name refers to, narrowed by district when given."""
        raise NotImplementedError

    def local_body(self, research_local_body: str | None) -> LgdMatch | None:
        """The LGD urban local body joined to a research data local body (by department name)."""
        raise NotImplementedError

    def entry(self, entry_id: str) -> Mapping[str, Any]:
        raise NotImplementedError
