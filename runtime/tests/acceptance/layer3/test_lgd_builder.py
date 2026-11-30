"""The LGD builder on synthetic reports shaped like the official downloads (D048). No network, no real data."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from voice_runtime.workflow.civic.research import ASSETS
from voice_runtime.workflow.civic.vocab.lgd_build import build, read_raw_dir
from voice_runtime.workflow.civic.vocab.pack import load_pack, official_names, write_pack

pytestmark = pytest.mark.layer3

DISTRICTS = json.loads((ASSETS / "data/geo/tn_38_districts.json").read_text("utf-8"))["districts"]
LABELS = {"Chennai": "சென்னை", "Madurai": "மதுரை"}
TITLE = ["Local Government Directory", "Report of Tamil Nadu(State Code:33) State"]


def write_csv(path: Path, header: list[str], rows: list[list[str]], title: list[str] = TITLE) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        for t in title:
            w.writerow([t])
        w.writerow(header)
        w.writerows(rows)


@pytest.fixture
def raw(tmp_path: Path) -> Path:
    d = tmp_path / "raw"
    d.mkdir()
    names = [x["name"] for x in DISTRICTS]
    names[names.index("Kanniyakumari")] = "Kanyakumari"  # an LGD spelling the builder maps
    code = {n: str(500 + i) for i, n in enumerate(names)}
    write_csv(d / "d.csv", ["S. No.", "District Code", "District Version", "District Name (In English)",
                            "District Name (In Local)", "Census 2001 Code", "Census 2011 Code"],
              [[str(i), code[n], "1", n, "CHENNAI" if n == "Chennai" else "", "", ""] for i, n in enumerate(names)])
    write_csv(d / "ulb.csv", ["S.No.", "Localbody Type Code", "Localbody Type Name", "Localbody Code",
                              "Localbody Version", "Local Body Name (In English)", "Local Body Name (In Local)",
                              "Census 2001 Code", "Census 2011 Code"],
              [["1", "4", "Municipal Corporation", "7001", "1", "Greater Chennai Corporation",
                "பெருநகர சென்னை மாநகராட்சி", "", ""],
               ["2", "5", "Municipality", "7002", "1", "Nowhere", "Nowhere", "", ""]])
    write_csv(d / "cov.csv", ["S.No.", "State Name (In English)", "Local Body Code", "Local Body Name (In English)",
                              "Census 2011 Code", "District Code", "District Name (In English)", "Subdistrict Code",
                              "Subdistrict Name (In English)", "Village Code", "Village Name (In English)"],
              [["1", "Tamil Nadu", "7001", "Greater Chennai Corporation", "", code["Chennai"], "Chennai", "60",
                "Velachery", "8001", "Velachery"]])
    write_csv(d / "pri.csv", ["S.No.", "Localbody Type Code", "Localbody Type Name", "Localbody Code",
                              "Localbody Version", "Localbody Name (In English)", "Localbody Name (In Local)",
                              "Parent Localbody Code"],
              [["1", "3", "Gram Panchayat", "9001", "1", "Pudur", "புதூர்", "9100"],
               ["2", "3", "Gram Panchayat", "9002", "1", "Kallanai", "கல்லணை", "9100"],
               ["3", "2", "Panchayat Samiti", "9100", "1", "Melur", "மேலூர்", "9200"],
               ["4", "1", "Zila Panchayat", "9200", "1", "Madurai", "மதுரை", ""]])
    m = code["Madurai"]
    write_csv(d / "vil.csv", ["S.No.", "District Code", "District Name (In English)", "Sub-District Code",
                              "Sub-District Name (In English)", "Village Code", "Village Version",
                              "Village Name (In English)", "Village Name (In Local)", "Village Status",
                              "Census 2001 Code", "Census 2011 Code", "Remark"],
              [["1", code["Chennai"], "Chennai", "60", "Velachery", "8001", "1", "Velachery", "", "Inhabitant", "", "", ""],
               ["2", m, "Madurai", "61", "Melur", "8002", "1", "Pudur", "புதூர்", "Inhabitant", "", "", ""],
               ["3", m, "Madurai", "61", "Melur", "8003", "1", "Pudur Rf", "", "Forest", "", "", ""],
               ["4", m, "Madurai", "61", "Melur", "8004", "1", "Old Pudur", "", "Un-Inhabitant", "", "", ""],
               ["5", m, "Madurai", "61", "Melur", "8005", "1", "broken row"]])
    write_csv(d / "gp.csv", ["S.No.", "District Code", "District Name (In English)", "District Census 2011 Code",
                             "District Census 2001 Code", "Subdistrict Code", "Subdistrict Name (In English)",
                             "Subdistrict Census 2011 Code", "Subdistrict Census 2001 Code", "Village Code",
                             "Village Name (In English)", "Village Census 2011 Code", "Village Census 2001 Code",
                             "Local Body Code", "Local Body Name (In English)"],
              [["1", m, "Madurai", "", "", "61", "Melur", "", "", "8002", "Pudur", "", "", "9001", "Pudur"],
               ["2", m, "Madurai", "", "", "61", "Melur", "", "", "8002", "Pudur", "", "", "9002", "Kallanai"],
               ["3", code["Chennai"], "Chennai", "", "", "60", "Velachery", "", "", "8001", "Velachery", "", "", "", ""]])
    return d


def built(raw: Path):
    bodies = [{"department": "Greater Chennai Corporation", "place_name": "Chennai", "district": "Chennai",
               "level": "gcc"}]
    return build(read_raw_dir(raw), "2026-11-30", DISTRICTS, bodies, LABELS)


def test_builder_identifies_reports_by_header(raw: Path):
    reports = read_raw_dir(raw)
    assert set(reports) == {"districts", "urban_local_bodies", "ulb_coverage", "pri_local_bodies", "villages",
                            "gp_mapping"}
    assert len(reports["districts"].rows) == 38
    assert reports["villages"].dropped["column count"] == 1


def test_a_report_titled_for_another_state_is_refused(raw: Path):
    p = raw / "d.csv"
    p.write_text(p.read_text("utf-8").replace("State Code:33", "State Code:29"), "utf-8")
    with pytest.raises(ValueError, match="state code"):
        read_raw_dir(raw)


def test_every_village_is_kept_with_its_status(raw: Path):
    b = built(raw)
    by_id = {e["id"]: e for e in b.entries}
    assert by_id["lgd:village:8002"]["status"] == "Inhabitant"
    assert by_id["lgd:village:8003"]["status"] == "Forest"
    assert by_id["lgd:village:8004"]["status"] == "Un-Inhabitant"
    assert b.counts["village_status"] == {"Forest": 1, "Inhabitant": 2, "Un-Inhabitant": 1}


def test_builder_joins_districts_bodies_and_villages(raw: Path, tmp_path: Path):
    b = built(raw)
    by_id = {e["id"]: e for e in b.entries}
    gcc = by_id["lgd:ulb:7001"]
    assert gcc["kind"] == "corporation" and gcc["parent"]["district"] == "Chennai"
    assert by_id["lgd:ulb:7002"]["parent"]["district"] is None  # no coverage rows: never joined by name
    assert [g["lgd_code"] for g in b.gaps] == ["7002"]
    assert by_id["lgd:village:8001"]["parent"]["local_bodies_lgd"] == ["7001"]
    assert by_id["lgd:village:8002"]["parent"]["local_bodies_lgd"] == ["9001", "9002"]  # split across two GPs
    assert by_id["lgd:pri:9100"]["kind"] == "panchayat_union"
    assert by_id["lgd:pri:9200"]["parent"]["district"] == "Madurai"
    assert b.joins["joined"]["Greater Chennai Corporation"]["lgd_code"] == "7001"
    pack = load_pack(write_pack(tmp_path / "pack", b.entries, {"name": "lgd_tn", "version": "t"},
                                {"joins.json": b.joins}))
    assert pack.extras["joins.json"] == b.joins


def test_official_and_recognition_names_are_separate(raw: Path):
    by_id = {e["id"]: e for e in built(raw).entries}
    chennai = next(e for e in by_id.values() if e["kind"] == "district" and e["gazetteer"]["name"] == "Chennai")
    assert official_names(chennai, "ta") == ["சென்னை"]  # from the Layer 3 labels; LGD's "CHENNAI" is not Tamil
    assert {n["source"] for n in chennai["names"]["official"]} == {"lgd", "layer3_labels"}
    assert chennai["names"]["recognition"] == [
        {"form": "chenai", "rule": "phonetic_key_v1", "derived_from": "Chennai"}]
    assert "chenai" not in official_names(chennai)


def test_builder_fails_when_a_district_does_not_join(raw: Path):
    reports = read_raw_dir(raw)
    reports["districts"].rows = reports["districts"].rows[1:]
    with pytest.raises(ValueError, match="did not join"):
        build(reports, "2026-11-30", DISTRICTS, [], LABELS)


def test_a_cycle_in_pri_parents_fails_the_build(raw: Path):
    p = raw / "pri.csv"
    p.write_text(p.read_text("utf-8").replace("Madurai,மதுரை,", "Madurai,மதுரை,9001"), "utf-8")
    with pytest.raises(ValueError, match="cycle"):
        built(raw)


def test_an_xls_that_is_not_spreadsheetml_is_refused(raw: Path):
    (raw / "binary.xls").write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + bytes(64))
    with pytest.raises(ValueError, match="not SpreadsheetML"):
        read_raw_dir(raw)


def test_an_unmatched_research_body_goes_to_review_with_nearest_candidates(raw: Path):
    bodies = [{"department": "Chennai Metro Corporation", "place_name": "Chenai Metro", "district": "Chennai",
               "level": "corporation"}]
    b = build(read_raw_dir(raw), "2026-11-30", DISTRICTS, bodies, LABELS)
    assert "Chennai Metro Corporation" not in b.joins["joined"]
    item = b.joins["review"]["Chennai Metro Corporation"]
    assert item["nearest"][0]["lgd_code"] == "7001"


def test_a_reviewed_pair_joins_with_its_reviewer_and_date(raw: Path):
    bodies = [{"department": "Chennai Metro Corporation", "place_name": "Chenai Metro", "district": "Chennai",
               "level": "corporation"}]
    reviewed = {"Chennai Metro Corporation": {"lgd_code": "7001", "reviewer": "owner", "reviewed_on": "2026-11-30"}}
    b = build(read_raw_dir(raw), "2026-11-30", DISTRICTS, bodies, LABELS, reviewed)
    j = b.joins["joined"]["Chennai Metro Corporation"]
    assert j["method"] == "reviewed" and j["reviewer"] == "owner" and j["reviewed_on"] == "2026-11-30"
    with pytest.raises(ValueError, match="reviewer"):
        build(read_raw_dir(raw), "2026-11-30", DISTRICTS, bodies, LABELS,
              {"Chennai Metro Corporation": {"lgd_code": "7001"}})


def test_changes_list_counts_by_kind_then_differences(raw: Path, tmp_path: Path):
    from voice_runtime.workflow.civic.vocab.pack import changes_markdown, provenance_by_reference

    entries, prov = provenance_by_reference(built(raw).entries)
    first = changes_markdown("lgd_tn", "v1", entries, None)
    assert "First version" in first and "| village | 4 |" in first
    v1 = load_pack(write_pack(tmp_path / "v1", entries, {"name": "lgd_tn", "version": "v1"}, compress=True,
                              provenance=prov))
    newer = [e for e in entries if e["id"] != "lgd:village:8004"]
    text = changes_markdown("lgd_tn", "v2", newer, v1)
    assert "0 added, 1 removed, 0 changed" in text and "lgd:village:8004" in text
