"""Vocabulary pack integrity (D048): hashes hold, and nothing enters a pack without a source and licence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from voice_runtime.workflow.civic.vocab.pack import PackError, entry_errors, load_pack, official_names, write_pack

pytestmark = pytest.mark.layer3

PROV = {
    "source": "lgd",
    "report": "urban_local_bodies",
    "url": "https://lgdirectory.gov.in/downloadDirectory.do",
    "retrieved_on": "2026-11-30",
    "licence": "LGD-copyright-policy",
    "attribution": "Local Government Directory, Ministry of Panchayati Raj",
}


def entry(code: str = "100", **over) -> dict:
    e = {
        "id": f"lgd:ulb:{code}",
        "kind": "corporation",
        "lgd_code": code,
        "names": {
            "official": [{"text": "Sample Corporation", "lang": "en", "source": "lgd"},
                         {"text": "மாதிரி", "lang": "ta", "source": "lgd"}],
            "recognition": [{"form": "sampel corporation", "rule": "phonetic_key_v1", "derived_from": "Sample Corporation"}],
        },
        "pronunciation": None,
        "provenance": [dict(PROV)],
    }
    e.update(over)
    return e


MANIFEST = {"name": "lgd_tn", "version": "test", "status": "candidate", "sources": [PROV]}


def test_a_complete_entry_has_no_errors():
    assert entry_errors(entry()) == []


@pytest.mark.parametrize("drop", ["source", "licence", "retrieved_on"])
def test_an_entry_without_source_or_licence_is_refused(drop):
    e = entry()
    del e["provenance"][0][drop]
    assert entry_errors(e)


def test_an_entry_with_no_provenance_is_refused():
    assert entry_errors(entry(provenance=[]))


def test_a_derived_alias_must_name_its_rule_and_base():
    e = entry()
    e["names"]["recognition"] = [{"form": "sampel"}]
    assert entry_errors(e)


def test_a_recognition_alias_must_derive_from_an_official_name():
    e = entry()
    assert entry_errors(e) == []
    e["names"]["recognition"] = [{"form": "sampel", "rule": "phonetic_key_v1", "derived_from": "Somewhere Else"}]
    assert any("not an official name" in err for err in entry_errors(e))


def test_an_entry_needs_an_official_name_with_a_cited_source():
    assert entry_errors(entry()) == []
    assert "no official name" in entry_errors(entry(names={"official": [], "recognition": []}))
    e = entry()
    e["names"]["official"][0]["source"] = "wikidata"  # not among the entry's provenance sources
    assert any("not one of the entry's sources" in err for err in entry_errors(e))


def test_only_official_names_are_offered_for_speech():
    e = entry()
    assert official_names(e) == ["Sample Corporation", "மாதிரி"]
    assert official_names(e, "ta") == ["மாதிரி"]
    assert "sampel corporation" not in official_names(e)


@pytest.mark.parametrize("licence", ["CC-BY-SA-4.0", "ODbL-1.0"])
def test_share_alike_data_never_enters_a_merged_pack(licence):
    e = entry()
    e["provenance"].append(dict(PROV, source="dakshina", licence=licence))
    assert entry_errors(e)


def test_write_refuses_a_bad_entry(tmp_path: Path):
    with pytest.raises(PackError):
        write_pack(tmp_path / "p", [entry(), entry("101", provenance=[])], MANIFEST)


def test_round_trip_and_manifest_hash(tmp_path: Path):
    out = write_pack(tmp_path / "p", [entry("2"), entry("1")], MANIFEST)
    pack = load_pack(out)
    assert [e["lgd_code"] for e in pack.entries] == ["1", "2"]  # sorted by id
    assert pack.manifest["entries"]["count"] == 2
    assert pack.ref == "lgd_tn@test"


def test_a_tampered_pack_fails_its_hash(tmp_path: Path):
    out = write_pack(tmp_path / "p", [entry()], MANIFEST)
    p = out / "entries.jsonl"
    p.write_bytes(p.read_bytes().replace(b"Sample Corporation", b"Sampel Corporation"))
    with pytest.raises(PackError, match="sha256"):
        load_pack(out)


def test_a_hand_added_entry_without_licence_fails_on_load(tmp_path: Path):
    """An entry slipped in past the builder, with its manifest hash recomputed, still fails on provenance."""
    import hashlib

    out = write_pack(tmp_path / "p", [entry()], MANIFEST)
    bad = entry("9")
    del bad["provenance"][0]["licence"]
    p = out / "entries.jsonl"
    p.write_bytes(p.read_bytes() + (json.dumps(bad, ensure_ascii=False) + "\n").encode())
    m = json.loads((out / "MANIFEST.json").read_text("utf-8"))
    m["entries"]["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    m["entries"]["count"] = 2
    (out / "MANIFEST.json").write_text(json.dumps(m), "utf-8")
    with pytest.raises(PackError, match="licence"):
        load_pack(out)


def test_a_pack_version_is_written_once(tmp_path: Path):
    write_pack(tmp_path / "p", [entry()], MANIFEST)
    with pytest.raises(PackError, match="not empty"):
        write_pack(tmp_path / "p", [entry("2")], MANIFEST)


def test_a_manifest_cannot_name_a_file_outside_the_pack(tmp_path: Path):
    out = write_pack(tmp_path / "p", [entry()], MANIFEST, {"joins.json": {}})
    m = json.loads((out / "MANIFEST.json").read_text("utf-8"))
    m["files"] = {"../outside.json": "0" * 64}
    (out / "MANIFEST.json").write_text(json.dumps(m), "utf-8")
    with pytest.raises(PackError, match="plain file"):
        load_pack(out)
