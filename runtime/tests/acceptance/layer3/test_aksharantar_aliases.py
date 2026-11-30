"""Tamil-script recognition aliases from AI4Bharat Aksharantar (D048), on synthetic pairs and the newest pack.

- Only pairs whose romanized word is a word of an LGD place's English official name are used.
- Each pair's `source` is carried into provenance with its licence. CC-BY pairs keep their attribution,
  and Dakshina pairs (no licence on the card; share-alike upstream) never enter.
- Aliases go only to `names.recognition`; official names are unchanged.
- An alias that lands on two different places marks both `ambiguous_with` the other, and routing
  reports `ambiguous`.
- The newest pack is a gzipped candidate under 10 MB with a CHANGES.md, and the Tamil-script forms of
  Peelamedu and Hosur from Aksharantar find the same LGD places as their official English names.

The pack version is read from the data: the newest version folder, never a literal.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from voice_runtime.workflow.civic.research import ASSETS
from voice_runtime.workflow.civic.vocab.aksharantar import (
    LICENCES,
    add_aliases,
    place_tokens,
    read_pairs,
)
from voice_runtime.workflow.civic.vocab.lgd import LgdIndex, shared_index
from voice_runtime.workflow.civic.vocab.pack import Pack, entry_errors, load_pack

pytestmark = pytest.mark.layer3

PACKS = ASSETS / "data" / "vocab" / "lgd_tn"
LGD = {"lgd@t": {"source": "lgd", "retrieved_on": "2026-11-30", "licence": "LGD-copyright-policy"}}
META = {"dataset": "ai4bharat/Aksharantar", "revision": "r1", "file": "tam.zip", "retrieved_on": "2026-11-30"}


def ent(kind: str, code: str, en: str, district: str, ta: str | None = None, **parent) -> dict:
    prefix = {"village": "village", "village_panchayat": "pri", "municipality": "ulb"}[kind]
    names = [{"text": en, "lang": "en", "source": "lgd"}] + ([{"text": ta, "lang": "ta", "source": "lgd"}] if ta else [])
    return {"id": f"lgd:{prefix}:{code}", "kind": kind, "lgd_code": code, "names": {"official": names},
            "parent": {"district": district, **parent}, "provenance": ["lgd@t"]}


ENTRIES = [
    ent("municipality", "100", "Hosur", "Krishnagiri"),
    ent("village_panchayat", "200", "Peelamedu", "Erode", "பீளமேடு"),
    ent("village_panchayat", "300", "Kila Pudur", "Madurai"),
    ent("village_panchayat", "400", "Melur", "Salem"),
    ent("village_panchayat", "500", "Mela Pudur", "Salem"),
]


def write_pairs(path: Path, rows: list[tuple[str, str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for i, (roman, native, source) in enumerate(rows, 1):
            f.write(json.dumps({"unique_identifier": f"tam{i}", "native word": native, "english word": roman,
                                "source": source, "score": None}, ensure_ascii=False) + "\n")
    return path


@pytest.fixture
def pairs_file(tmp_path: Path) -> Path:
    return write_pairs(tmp_path / "tam_train.json", [
        ("hosur", "ஹொசூர்", "AK-NEI"),          # CC-BY
        ("peelamedu", "பிளமேடு", "Samanantar"),   # CC0
        ("peelamedu", "பீலமேடு", "Samanantar"),   # folds to the official Tamil name: no new alias
        ("kila", "கீழ", "IndicCorp"),
        ("pudur", "புதூர்", "IndicCorp"),
        ("melur", "மேலூர்", "Dakshina"),          # never enters
        ("kovil", "கோவில்", "IndicCorp"),         # not a word of any LGD place name
        ("mela", "மேல", "IndicCorp"),
    ])


def aliases(entry: dict) -> list[dict]:
    return [r for r in entry["names"].get("recognition", []) if r.get("rule") == "aksharantar_words_v1"]


def run(pairs_file: Path):
    pairs, dropped = read_pairs([pairs_file], place_tokens(ENTRIES))
    return add_aliases(ENTRIES, pairs, META), pairs, dropped


def test_only_pairs_whose_words_are_in_lgd_place_names_are_read(pairs_file: Path):
    _, pairs, dropped = run(pairs_file)
    assert {p.roman for p in pairs} == {"hosur", "peelamedu", "kila", "pudur", "mela"}
    assert dropped["Dakshina"] == 1, "Dakshina pairs are dropped and counted"


def test_aliases_go_to_recognition_with_each_pairs_source_and_licence(pairs_file: Path):
    (entries, prov, _), _, _ = run(pairs_file)
    by_id = {e["id"]: e for e in entries}
    hosur = by_id["lgd:ulb:100"]
    assert hosur["names"]["official"] == ENTRIES[0]["names"]["official"], "official names are unchanged"
    (a,) = aliases(hosur)
    assert (a["form"], a["derived_from"]) == ("ஹொசூர்", "Hosur")
    assert [p["source"] for p in a["pairs"]] == ["aksharantar:AK-NEI"]
    rec = prov["aksharantar:AK-NEI@2026-11-30"]
    assert rec["licence"] == "CC-BY-4.0" and "Aksharantar" in rec["attribution"]
    assert "aksharantar:AK-NEI@2026-11-30" in hosur["provenance"]
    assert prov["aksharantar:Samanantar@2026-11-30"]["licence"] == "CC0-1.0"
    assert all(not entry_errors(e, {**LGD, **prov}) for e in entries)


def test_no_alias_repeats_an_official_tamil_name(pairs_file: Path):
    (entries, _, _), _, _ = run(pairs_file)
    peelamedu = next(e for e in entries if e["id"] == "lgd:pri:200")
    assert [a["form"] for a in aliases(peelamedu)] == ["பிளமேடு"]


def test_a_many_word_name_gets_an_alias_only_when_every_word_has_a_pair(pairs_file: Path):
    (entries, _, _), _, _ = run(pairs_file)
    by_id = {e["id"]: e for e in entries}
    assert [a["form"] for a in aliases(by_id["lgd:pri:300"])] == ["கீழ புதூர்"]
    assert aliases(by_id["lgd:pri:400"]) == [], "Melur's only pair is Dakshina's"


def test_an_alias_on_two_places_marks_both_ambiguous(tmp_path: Path):
    rows = [("kila", "மேல", "IndicCorp"), ("pudur", "புதூர்", "IndicCorp"), ("mela", "மேல", "IndicCorp")]
    pairs, _ = read_pairs([write_pairs(tmp_path / "p.json", rows)], place_tokens(ENTRIES))
    entries, prov, report = add_aliases(ENTRIES, pairs, META)
    by_id = {e["id"]: e for e in entries}
    (a300,) = aliases(by_id["lgd:pri:300"])
    (a500,) = aliases(by_id["lgd:pri:500"])
    assert a300["form"] == a500["form"] == "மேல புதூர்"
    assert a300["ambiguous_with"] == ["lgd:pri:500"] and a500["ambiguous_with"] == ["lgd:pri:300"]
    assert report["collisions"]["after"] == report["collisions"]["before"] + 1
    index = LgdIndex(Pack("t", "1", {"provenance": {**LGD, **prov}}, tuple(entries)))
    (places,) = index.mentions("மேல புதூர்")
    assert {p.entry_id for p in places} == {"lgd:pri:300", "lgd:pri:500"}


def newest_pack():
    return max((d for d in PACKS.iterdir() if d.is_dir()), key=lambda d: d.name)


def test_the_newest_pack_carries_aksharantar_as_a_gzipped_candidate():
    d = newest_pack()
    pack = load_pack(d)
    assert pack.manifest["status"].startswith("candidate")
    assert pack.manifest["entries"]["file"] == "entries.jsonl.gz"
    assert sum(p.stat().st_size for p in d.iterdir()) < 10 * 1024 * 1024
    assert "CHANGES.md" in pack.manifest["docs"] and "aksharantar" in (d / "CHANGES.md").read_text("utf-8").lower()
    used = {k: v for k, v in pack.manifest["provenance"].items() if k.startswith("aksharantar:")}
    assert used, "no Aksharantar provenance"
    for v in used.values():
        assert v["licence"] == LICENCES[v["source"].split(":", 1)[1]]
        if v["licence"] == "CC-BY-4.0":
            assert v["attribution"]
    assert not any("Dakshina" in k for k in used)


@pytest.mark.parametrize(("latin", "tamil"), [("Peelamedu", "பீலமேடு"), ("Peelamedu", "பீளமேடு"),
                                              ("Hosur", "ஹொசூர்")])
def test_tamil_script_forms_find_the_same_lgd_places_as_the_official_name(latin: str, tamil: str):
    index = shared_index(newest_pack())
    (by_latin,) = index.mentions(latin)
    (by_tamil,) = index.mentions(tamil)
    assert {p.entry_id for p in by_tamil} == {p.entry_id for p in by_latin}
    assert all(p.name == latin for p in by_tamil), "the place is reported by its official name"
