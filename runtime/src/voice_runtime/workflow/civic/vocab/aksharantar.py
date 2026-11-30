"""Tamil-script recognition aliases from AI4Bharat Aksharantar (D048).

Aksharantar pairs a native Tamil word with a romanized one, and tags each pair with its `source`. The
dataset card (revision e418c1f) licenses mined pairs (IndicCorp, Samanantar) and existing sources under
CC0, and manually collected pairs (the AK-* sets) under CC-BY. It names no licence for Dakshina, whose own
release is CC BY-SA 4.0, so Dakshina pairs never enter: share-alike stays out of merged packs.

Rule aksharantar_words_v1: a pair is read only when its romanized word is a word of an LGD place's
English official name. A name gets a Tamil-script alias only when every word has a pair; the alias is
those Tamil words in order. Aliases are recognition forms for matching only (never spoken or filed),
each citing its pairs and their sources. An alias whose key lands on two different places is marked
`ambiguous_with` the others, and routing asks which one.
"""

from __future__ import annotations

import itertools
import json
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .lgd import PLACE_KINDS, LgdIndex, name_key, phonetic_key, word_key
from .pack import Pack

RULE = "aksharantar_words_v1"
CC_BY_ATTRIBUTION = ("AI4Bharat Aksharantar (Madhani et al., 2022, arXiv:2205.03018), "
                     "https://indicnlp.ai4bharat.org/aksharantar/, CC-BY 4.0")
# Per-pair source -> licence, from the dataset card. A source not listed here is dropped and counted.
LICENCES = {
    "IndicCorp": "CC0-1.0",
    "Samanantar": "CC0-1.0",
    "Existing": "CC0-1.0",
    "Wikidata": "CC0-1.0",  # the card is silent; Wikidata's own data is CC0
    "AK-NEI": "CC-BY-4.0",
    "AK-NEF": "CC-BY-4.0",
    "AK-Uni": "CC-BY-4.0",
    "AK-Freq": "CC-BY-4.0",
}
MAX_PER_WORD = 3  # Tamil spellings kept per romanized word, most attested first
MAX_PER_NAME = 4  # aliases kept per official name
MAX_LINE = 4096
_LATIN = re.compile(r"[a-z]+")
_TAMIL_WORD = re.compile(r"[஀-௿]+")
_VOICING = str.maketrans("dgbj", "tkps")  # Tamil script does not mark voicing, so neither does the check


@dataclass(frozen=True)
class Pair:
    file: str
    uid: str
    roman: str
    native: str
    source: str


def _en_names(entry: Mapping[str, Any]) -> list[str]:
    return [n["text"] for n in entry["names"]["official"] if n["lang"] == "en"]


def _words(name: str) -> list[str]:
    return _LATIN.findall(unicodedata.normalize("NFKD", name).casefold())


def place_tokens(entries: Iterable[Mapping[str, Any]]) -> set[str]:
    """The Latin words of every place's English official name."""
    return {w for e in entries if e["kind"] in PLACE_KINDS for n in _en_names(e) for w in _words(n)}


def _loose(roman: str) -> str:
    return phonetic_key(roman).translate(_VOICING)


def official_tamil_words(entries: Iterable[Mapping[str, Any]]) -> dict[str, set[str]]:
    """Tamil word key -> the loose keys of the English words LGD pairs it with, word for word.

    Only names with one English and one Tamil official form of the same word count are aligned.
    """
    truth: dict[str, set[str]] = defaultdict(set)
    for e in entries:
        en = [n["text"] for n in e["names"]["official"] if n["lang"] == "en"]
        ta = [n["text"] for n in e["names"]["official"] if n["lang"] == "ta"]
        if len(en) != 1 or len(ta) != 1:
            continue
        en_words, ta_words = _words(en[0]), _TAMIL_WORD.findall(unicodedata.normalize("NFC", ta[0]))
        if len(en_words) == len(ta_words):
            for w, t in zip(en_words, ta_words, strict=True):
                truth[word_key(t)].add(_loose(w))
    return truth


def read_pairs(files: list[Path], wanted: set[str], entries: Iterable[Mapping[str, Any]] = ()
               ) -> tuple[list[Pair], Counter[str]]:
    """Pairs whose romanized word is in `wanted`, from JSON-lines files; the rest are never kept.

    Untrusted input: an over-long line, a native word that is not one Tamil-script word, or a source
    without a known licence is dropped and counted by reason. So is a pair that contradicts LGD's own
    official names: its Tamil word is official for other English words, never for this one.
    """
    truth = official_tamil_words(entries)
    pairs: list[Pair] = []
    dropped: Counter[str] = Counter()
    for path in files:
        with path.open(encoding="utf-8") as f:
            for line in f:
                if len(line) > MAX_LINE:
                    dropped["line too long"] += 1
                    continue
                r = json.loads(line)
                roman = str(r.get("english word") or "").casefold()
                if roman not in wanted:
                    continue
                source = str(r.get("source") or "")
                native = unicodedata.normalize("NFC", str(r.get("native word") or ""))
                if source not in LICENCES:
                    dropped[source or "no source"] += 1
                elif not _TAMIL_WORD.fullmatch(native):
                    dropped["native word not Tamil script"] += 1
                elif (known := truth.get(word_key(native))) and _loose(roman) not in known:
                    dropped["contradicts an LGD official name"] += 1
                else:
                    pairs.append(Pair(path.name, str(r.get("unique_identifier")), roman, native, source))
    return pairs, dropped


def provenance_id(source: str, retrieved_on: str) -> str:
    return f"aksharantar:{source}@{retrieved_on}"


def _record(source: str, meta: Mapping[str, str]) -> dict[str, Any]:
    rec = {"source": f"aksharantar:{source}", "dataset": meta["dataset"], "revision": meta["revision"],
           "file": meta["file"], "retrieved_on": meta["retrieved_on"], "licence": LICENCES[source],
           "pair_source": source}
    if LICENCES[source] == "CC-BY-4.0":
        rec["attribution"] = CC_BY_ATTRIBUTION
    return rec


def collisions(entries: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    """Name keys that land on two or more different places, with those places' entry IDs."""
    return LgdIndex(Pack("tmp", "tmp", {}, tuple(entries))).collisions()


def add_aliases(entries: Iterable[Mapping[str, Any]], pairs: list[Pair], meta: Mapping[str, str]
                ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    """New entries with Aksharantar aliases in `names.recognition`, their provenance records, and a report."""
    entries = [dict(e) for e in entries]
    by_word: dict[str, Counter[str]] = defaultdict(Counter)
    attest: dict[tuple[str, str], list[Pair]] = defaultdict(list)
    for p in pairs:
        by_word[p.roman][p.native] += 1
        attest[(p.roman, p.native)].append(p)
    spellings = {w: [t for t, _ in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_PER_WORD]]
                 for w, c in by_word.items()}

    before = collisions(entries)
    prov: dict[str, dict[str, Any]] = {}
    added: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        if e["kind"] not in PLACE_KINDS:
            continue
        have = {name_key(n["text"]) for n in e["names"]["official"]}
        have |= {name_key(r["form"]) for r in e["names"].get("recognition", [])}
        new: list[dict[str, Any]] = []
        for name in _en_names(e):
            words = _words(name)
            if not words or any(w not in spellings for w in words):
                continue
            for combo in itertools.islice(itertools.product(*(spellings[w] for w in words)), MAX_PER_NAME):
                form = " ".join(combo)
                if name_key(form) in have:
                    continue
                have.add(name_key(form))
                used = [p for w, t in zip(words, combo, strict=True) for p in attest[(w, t)]]
                new.append({"form": form, "derived_from": name, "rule": RULE,
                            "pairs": [{"id": f"{p.file}#{p.uid}", "source": f"aksharantar:{p.source}"}
                                      for p in sorted(set(used), key=lambda p: (p.file, p.uid))]})
        if new:
            sources = sorted({p["source"].split(":", 1)[1] for a in new for p in a["pairs"]})
            for s in sources:
                prov.setdefault(provenance_id(s, meta["retrieved_on"]), _record(s, meta))
            e["names"] = {**e["names"], "recognition": [*e["names"].get("recognition", []), *new]}
            e["provenance"] = [*e["provenance"], *(provenance_id(s, meta["retrieved_on"]) for s in sources)]
            added[e["id"]] = new

    after = collisions(entries)
    for eid, new in added.items():
        for a in new:
            others = [i for i in after.get(name_key(a["form"]), []) if i != eid]
            if others:
                a["ambiguous_with"] = others
    by_id = {e["id"]: e for e in entries}
    gained_first = sum(1 for eid, new in added.items() if not _had_tamil(by_id[eid], new))
    changed = sorted(set(after) - set(before)) + sorted(k for k in set(after) & set(before) if after[k] != before[k])
    cross = sorted(k for k in changed if len({name_key(_en_names(by_id[i])[0]) for i in after[k]}) > 1)
    report = {
        "pairs_read": len(pairs),
        "pairs_by_source": dict(sorted(Counter(p.source for p in pairs).items())),
        "places_with_new_alias": len(added),
        "places_with_first_tamil_form": gained_first,
        "aliases": sum(len(v) for v in added.values()),
        "collisions": {"before": len(before), "after": len(after),
                       "new_keys": sorted(set(after) - set(before)),
                       "grown_keys": sorted(k for k in set(after) & set(before) if after[k] != before[k]),
                       # new or grown keys whose places have different English official names
                       "cross_name_keys": {k: after[k] for k in cross}},
    }
    return entries, prov, report


def locality_aliases(localities: list[tuple[str, str]], pairs: list[Pair], entries: Iterable[Mapping[str, Any]],
                     meta: Mapping[str, str]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Tamil-script aliases for research localities (district, Latin name), by the same rule as LGD places.

    Each alias lists `ambiguous_with`: the LGD places and other localities its key also lands on.
    """
    by_word: dict[str, Counter[str]] = defaultdict(Counter)
    attest: dict[tuple[str, str], list[Pair]] = defaultdict(list)
    for p in pairs:
        by_word[p.roman][p.native] += 1
        attest[(p.roman, p.native)].append(p)
    spellings = {w: [t for t, _ in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_PER_WORD]]
                 for w, c in by_word.items()}
    index = LgdIndex(Pack("tmp", "tmp", {}, tuple(entries)))
    prov: dict[str, dict[str, Any]] = {}
    out: list[dict[str, Any]] = []
    for district, name in localities:
        words = _words(name)
        if not words or any(w not in spellings for w in words):
            continue
        seen: set[str] = set()
        aliases = []
        for combo in itertools.islice(itertools.product(*(spellings[w] for w in words)), MAX_PER_NAME):
            form = " ".join(combo)
            if name_key(form) in seen:
                continue
            seen.add(name_key(form))
            used = sorted({p for w, t in zip(words, combo, strict=True) for p in attest[(w, t)]},
                          key=lambda p: (p.file, p.uid))
            for p in used:
                prov.setdefault(provenance_id(p.source, meta["retrieved_on"]), _record(p.source, meta))
            aliases.append({"form": form, "derived_from": name, "rule": RULE,
                            "pairs": [{"id": f"{p.file}#{p.uid}", "source": f"aksharantar:{p.source}"} for p in used]})
        out.append({"district": district, "name": name, "aliases": aliases})
    keys: dict[str, set[str]] = defaultdict(set)
    for loc in out:
        for a in loc["aliases"]:
            keys[name_key(a["form"])].add(f"locality:{loc['district']}:{loc['name']}")
    for loc in out:
        me = f"locality:{loc['district']}:{loc['name']}"
        for a in loc["aliases"]:
            k = name_key(a["form"])
            ids = index.place_ids(k)
            others = sorted((keys[k] - {me}) | set(ids))
            if others:
                a["ambiguous_with"] = others
    doc = {"rule": RULE, "retrieved_on": meta["retrieved_on"],
           "about": "Tamil-script aliases for the district file's localities, for matching only (D048).",
           "localities": out}
    return doc, prov


def _had_tamil(entry: Mapping[str, Any], new: list[dict[str, Any]]) -> bool:
    """Whether the entry had a Tamil-script name or alias before this rule's aliases."""
    old = [n["text"] for n in entry["names"]["official"]] + [
        r["form"] for r in entry["names"].get("recognition", []) if r not in new]
    return any(_TAMIL_WORD.search(t) for t in old)
