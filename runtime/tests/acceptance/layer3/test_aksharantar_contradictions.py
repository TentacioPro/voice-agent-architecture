"""An Aksharantar pair that contradicts LGD's own official English-Tamil names is dropped (D048).

Mined pairs carry noise: Samanantar maps "palamedu" to பீளமேடு, which LGD gives as the Tamil name of
Peelamedu. Such a pair would make a Tamil-script Peelamedu land on Palamedu too, a new false match.
LGD's official pairs are the ground truth: a pair whose Tamil word is an official Tamil word of other
names, and whose romanized word is none of them, is dropped and counted. A variant spelling of a name's
own Tamil word stays.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from voice_runtime.workflow.civic.vocab.aksharantar import add_aliases, place_tokens, read_pairs

pytestmark = pytest.mark.layer3

META = {"dataset": "ai4bharat/Aksharantar", "revision": "r1", "file": "tam.zip", "retrieved_on": "2026-11-30"}


def ent(code: str, en: str, ta: str | None) -> dict:
    names = [{"text": en, "lang": "en", "source": "lgd"}] + ([{"text": ta, "lang": "ta", "source": "lgd"}] if ta else [])
    return {"id": f"lgd:pri:{code}", "kind": "village_panchayat", "lgd_code": code, "names": {"official": names},
            "parent": {"district": "Erode"}, "provenance": ["lgd@t"]}


ENTRIES = [ent("1", "Peelamedu", "பீளமேடு"), ent("2", "Palamedu", "பாலமேடு"), ent("3", "Kila Pudur", "கீழ புதூர்")]


def test_a_pair_that_contradicts_an_official_tamil_name_is_dropped(tmp_path: Path):
    rows = [("palamedu", "பீளமேடு", "Samanantar"),  # Peelamedu's official Tamil word, not Palamedu's
            ("palamedu", "பலமேடு", "IndicCorp"),    # a variant spelling: stays
            ("pudur", "புதூர்", "IndicCorp"),        # agrees with Kila Pudur's official words: stays
            ("kila", "கீழ", "IndicCorp")]
    path = tmp_path / "p.json"
    path.write_text("".join(json.dumps({"unique_identifier": f"tam{i}", "native word": t, "english word": r,
                                        "source": s}, ensure_ascii=False) + "\n"
                            for i, (r, t, s) in enumerate(rows)), "utf-8")
    pairs, dropped = read_pairs([path], place_tokens(ENTRIES), ENTRIES)
    assert dropped["contradicts an LGD official name"] == 1
    assert ("palamedu", "பீளமேடு") not in {(p.roman, p.native) for p in pairs}
    entries, _, _ = add_aliases(ENTRIES, pairs, META)
    palamedu = next(e for e in entries if e["id"] == "lgd:pri:2")
    assert [r["form"] for r in palamedu["names"].get("recognition", []) if r.get("rule")] == ["பலமேடு"]
