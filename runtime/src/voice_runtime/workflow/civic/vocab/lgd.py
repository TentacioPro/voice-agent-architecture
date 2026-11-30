"""LGD lookups over a verified pack (D048): names to entities, and entities to the body with jurisdiction.

`phonetic_key` folds common romanization variants of Tamil names (Thiru/Tiru, oo/u, doubled
consonants) so a spoken spelling meets the official one. It is deliberately small: a name that
differs by more than these rules does not match, and a name shared by several places is ambiguous.
Recognition aliases are used here for matching only; every name this module returns is official.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .pack import Pack, load_pack, official_names

_LATIN = re.compile(r"[a-z]+")
_WORD = re.compile(r"[a-z0-9]+|[஀-௿]+")
_DIGRAPHS = (("th", "t"), ("dh", "d"), ("zh", "l"), ("sh", "s"), ("ph", "p"), ("kh", "k"), ("bh", "b"),
             ("gh", "g"), ("w", "v"), ("oo", "u"), ("ee", "i"), ("aa", "a"))
_DOUBLE = re.compile(r"([a-z])\1+")
_TA_FOLD = str.maketrans({"ள": "ல", "ழ": "ல", "ண": "ன", "ற": "ர", "ந": "ன"})

# Kinds a caller names as a place. Panchayat unions, blocks, and sub-districts are often named after a
# town (Hosur, Tiruppur), so they are administrative tiers here, never a place mention.
PLACE_KINDS = frozenset({"village", "village_panchayat", "town_panchayat", "municipality", "corporation",
                         "urban_local_body"})
BODY_KINDS = frozenset({"village_panchayat", "town_panchayat", "municipality", "corporation", "urban_local_body"})
# Every tier of local body, for the alias guard only: unions and district panchayats are never places.
LOCAL_BODY_KINDS = BODY_KINDS | {"panchayat_union", "district_panchayat"}
MIN_LATIN_KEY = 4  # shorter romanized words ("la", "ku") are never place names on their own
MAX_WORDS = 4


def phonetic_key(text: str) -> str:
    """Romanized key, rule phonetic_key_v1: lowercase Latin words with variant spellings folded."""
    words = _LATIN.findall(unicodedata.normalize("NFKD", text or "").casefold())
    out = []
    for w in words:
        for a, b in _DIGRAPHS:
            w = w.replace(a, b)
        out.append(_DOUBLE.sub(r"\1", w))
    return " ".join(out)


def word_key(word: str) -> str:
    """The key of one spoken or written word: Tamil script folded, Latin through phonetic_key."""
    w = unicodedata.normalize("NFC", word).casefold()
    if any("஀" <= ch <= "௿" for ch in w):
        return w.translate(_TA_FOLD)
    return phonetic_key(w)


def name_key(name: str) -> str:
    return " ".join(k for k in (word_key(w) for w in _WORD.findall(unicodedata.normalize("NFC", name).casefold())) if k)


@dataclass(frozen=True)
class Body:
    """The local body with jurisdiction over a place, by its official name."""

    lgd_code: str
    kind: str
    name: str
    district: str | None
    parent_lgd: str | None  # a panchayat's union, from the local-body hierarchy


@dataclass(frozen=True)
class PlaceMatch:
    """One distinct place a mention names: an LGD entity and the body (or bodies) over it."""

    entry_id: str
    kind: str
    lgd_code: str
    name: str  # official
    district: str | None
    bodies: tuple[Body, ...]


class LgdIndex:
    """Name -> LGD places for one pinned pack."""

    def __init__(self, pack: Pack) -> None:
        self.pack = pack
        self._by_id = {e["id"]: e for e in pack.entries}
        self._bodies = {e["lgd_code"]: e for e in pack.entries if e["kind"] in BODY_KINDS}
        self._any = {e["lgd_code"]: e for e in pack.entries if e["kind"] in LOCAL_BODY_KINDS}
        self._keys: dict[str, set[str]] = defaultdict(set)
        for e in pack.entries:
            if e["kind"] not in PLACE_KINDS:
                continue
            for n in e["names"]["official"]:
                self._keys[name_key(n["text"])].add(e["id"])
            for r in e["names"].get("recognition", []):
                self._keys[name_key(r["form"])].add(e["id"])
        self._locality_keys: dict[str, set[str]] = defaultdict(set)
        for loc in (pack.extras.get("locality_aliases.json") or {}).get("localities", []):
            # research localities by their Tamil-script aliases: places with no LGD code of their own
            e = {"id": f"locality:{loc['district']}:{loc['name']}", "kind": "locality", "lgd_code": "",
                 "names": {"official": [{"text": loc["name"], "lang": "en"}]}, "parent": {"district": loc["district"]}}
            self._by_id[e["id"]] = e
            for a in loc["aliases"]:
                self._locality_keys[name_key(a["form"])].add(e["id"])
        self._locality_keys.pop("", None)
        # A union or district panchayat named after a town stands for that town's urban body (D049).
        town = {(e["parent"].get("district"), name_key(n["text"])): e["lgd_code"]
                for e in pack.entries if e["id"].startswith("lgd:ulb:") for n in e["names"]["official"]}
        self._body_keys: dict[str, set[str]] = defaultdict(set)
        for e in self._any.values():
            names = [n["text"] for n in e["names"]["official"]] + [r["form"] for r in e["names"].get("recognition", [])]
            stands_for = e["lgd_code"]
            if e["kind"] in ("panchayat_union", "district_panchayat"):
                en = [name_key(n) for n in official_names(e, "en")]
                stands_for = next((town[(e["parent"].get("district"), k)] for k in en
                                   if (e["parent"].get("district"), k) in town), stands_for)
            for k in {name_key(n) for n in names}:
                self._body_keys[k].add(stands_for)
        self._body_keys.pop("", None)
        self.joins: Mapping[str, Mapping[str, Any]] = (pack.extras.get("joins.json") or {}).get("joined", {})
        self.union_mismatch: Mapping[str, Any] = (pack.manifest.get("crosscheck") or {}).get("village_union_mismatch", {})

    @property
    def ref(self) -> str:
        return self.pack.ref

    def entry(self, entry_id: str) -> Mapping[str, Any]:
        return self._by_id[entry_id]

    def body(self, lgd_code: str | None) -> Body | None:
        e = self._bodies.get(lgd_code or "")
        if e is None:
            return None
        return Body(e["lgd_code"], e["kind"], official_names(e, "en")[0] if official_names(e, "en") else
                    official_names(e)[0], e["parent"].get("district"), e["parent"].get("parent_lgd"))

    def joined_body(self, research_local_body: str | None) -> Body | None:
        """The LGD body joined to a research-data local body, exactly or by a reviewer; else None."""
        j = self.joins.get(research_local_body or "")
        return self.body(j["lgd_code"]) if j else None

    def bodies_named(self, name: str) -> dict[str, Body]:
        """The LGD local bodies, of any tier, whose official name or recognition alias is this whole name.

        A union or district panchayat named after a town in its district is reported as that town's
        urban body, since a caller saying the town means the urban body (D049).
        """
        codes = self._body_keys.get(name_key(name), set())
        return {c: self._tier_body(c) for c in sorted(codes)}

    def _tier_body(self, code: str) -> Body:
        e = self._any.get(code) or self._bodies[code]
        en = official_names(e, "en")
        return Body(code, e["kind"], en[0] if en else official_names(e)[0], e["parent"].get("district"),
                    e["parent"].get("parent_lgd"))

    def place_ids(self, key: str) -> list[str]:
        """The distinct places (as `mentions` counts them) that one name key lands on."""
        ids = self._keys.get(key)
        return [p.entry_id for p in self._places(ids, key)] if ids else []

    def collisions(self) -> dict[str, list[str]]:
        """Name keys that land on two or more different places (as `mentions` counts them), with their IDs."""
        out = {}
        for key, ids in self._keys.items():
            if len(ids) > 1 and len(places := self._places(ids, key)) > 1:
                out[key] = sorted(p.entry_id for p in places)
        return dict(sorted(out.items()))

    def mentions(self, text: str, stop: Iterable[str] = (), localities: bool = False) -> list[tuple[PlaceMatch, ...]]:
        """Each place mention in the text, longest first and not overlapping, as its distinct places.

        With `localities`, research localities named by their Tamil-script aliases count too, as places of
        kind `locality` with no LGD code; routing maps each to the research body for its district.
        """
        stop_keys = {word_key(w) for w in stop}
        words = [word_key(w) for w in _WORD.findall(unicodedata.normalize("NFC", text or "").casefold())]
        found: list[tuple[PlaceMatch, ...]] = []
        taken: set[int] = set()
        for n in range(MAX_WORDS, 0, -1):
            for i in range(len(words) - n + 1):
                span = set(range(i, i + n))
                if span & taken:
                    continue
                key = " ".join(words[i : i + n])
                if n == 1 and (key in stop_keys or (key.isascii() and len(key) < MIN_LATIN_KEY)):
                    continue
                ids = self._keys.get(key, set()) | (self._locality_keys.get(key, set()) if localities else set())
                if ids:
                    taken |= span
                    found.append(self._places(ids, key))
        return found

    def _places(self, ids: set[str], key: str) -> tuple[PlaceMatch, ...]:
        """Distinct places for one name: a village and its own same-named panchayat are one place."""
        entries = [self._by_id[i] for i in sorted(ids)]
        own_bodies = {e["lgd_code"] for e in entries if e["kind"] in BODY_KINDS}
        out: list[PlaceMatch] = []
        for e in entries:
            if e["kind"] == "village" and own_bodies & set(e["parent"].get("local_bodies_lgd", [])):
                continue  # the same place as its own panchayat, which stands for it
            codes = [e["lgd_code"]] if e["kind"] in BODY_KINDS else e["parent"].get("local_bodies_lgd", [])
            bodies = tuple(b for b in (self.body(c) for c in codes) if b is not None)
            en = official_names(e, "en")
            out.append(PlaceMatch(e["id"], e["kind"], e["lgd_code"], en[0] if en else official_names(e)[0],
                                  e["parent"].get("district"), bodies))
        return tuple(out)


_SHARED: dict[Path, LgdIndex] = {}
_SHARED_LOCK = threading.Lock()


def shared_index(pack_dir: Path) -> LgdIndex:
    """The verified index for one pack version, loaded once per worker process and shared by every call.

    Indexes are read-only after construction, so calls share them without copying.
    """
    key = Path(pack_dir).resolve()
    with _SHARED_LOCK:  # concurrent first calls still load the pack once
        if key not in _SHARED:
            _SHARED[key] = LgdIndex(load_pack(key))
        return _SHARED[key]


def clear_shared_indexes() -> None:
    """Forget the shared indexes; the next call loads again. For checks and pack swaps between calls."""
    with _SHARED_LOCK:
        _SHARED.clear()
