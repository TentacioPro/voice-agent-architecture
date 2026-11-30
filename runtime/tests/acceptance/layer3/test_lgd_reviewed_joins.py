"""The owner's review of the research-body joins (D048), against the newest LGD pack.

- Every item the builder sent to review has a recorded decision, with the reviewer and date.
- A confirmed pair joins as `reviewed` and routes to its LGD body with `matched`.
- Sirkali's research district is corrected from LGD (Nagapattinam -> Mayiladuthurai), with LGD as the source.
- Namakkal and Tiruvannamalai: the identity is confirmed, the kind conflict stays open. Routing keeps the
  research kind and flags the conflict, so the route goes to review.
- The Regional Director escalation row is not a local body and is never joined.
- Every research row's district is audited against its LGD join; mismatches are reported, never fixed.

The pack version is read from the data: the newest version folder, never a literal.
"""

from __future__ import annotations

import json

import pytest

from voice_runtime.workflow.civic.research import ASSETS, CivicPlugin, load_research
from voice_runtime.workflow.civic.session import GrievanceSession
from voice_runtime.workflow.civic.vocab.lgd import shared_index
from voice_runtime.workflow.civic.vocab.lgd_build import join_research, research_district_mismatches
from voice_runtime.workflow.civic.vocab.pack import load_pack

from .conftest import say

pytestmark = pytest.mark.layer3

PACKS = ASSETS / "data" / "vocab" / "lgd_tn"
REVIEWER, REVIEWED_ON = "Abishek M", "2026-11-30"
ESCALATION = "Regional Director of Municipal Administration (escalation)"
SIRKALI = "Sirkali Municipality (Grade II)"
CONFIRMED = {
    "Adirampattinam Municipality (Grade II)": "252840",
    "Gudalur(Nilgiris) Municipality (Grade II)": "252639",
    "Idappadi Municipality (Grade I)": "252468",
    "Kollankodu Municipality (Grade II)": "253042",
    "Lalkudi Municipality (Grade II)": "252747",
    "Madhuranthagam Municipality (Grade II)": "252347",
    "Manamathurai Municipality (Grade II)": "252868",
    "Nandhivaram Gunduvancheri Municipality (Grade II)": "252329",
    "Pernampattu Municipality (Grade II)": "252350",
    "Puliyangudi Municipality (Grade II)": "252990",
    "Punjai Puliampatti Municipality (Grade II)": "252531",
    "Ranipettai Municipality (Selection Grade)": "252364",
    "Sankarankoil Municipality (Grade I)": "252992",
    "Solingar Municipality (Grade II)": "252360",
    "Theni-Allinagaram Municipality (Selection Grade)": "252905",
    "Thirukovillur Municipality (Grade II)": "252446",
    "Thiruninravur Municipality (Grade II)": "252275",
    "Udumalaipettai Municipality (Selection Grade)": "252683",
    "Ulunthuropettai Municipality (Grade II)": "252453",
    "Vellakovil Municipality (Grade II)": "252587",
    "Vickramasingapuram Municipality (Grade II)": "253015",
    SIRKALI: "252791",
}
KIND_CONFLICT = {
    "Namakkal City Municipal Corporation": "252518",
    "Tiruvannamalai City Municipal Corporation": "252434",
}


def newest_pack():
    return max((d for d in PACKS.iterdir() if d.is_dir()), key=lambda d: d.name)


def reviewed() -> dict:
    return json.loads((PACKS / "reviewed_joins.json").read_text("utf-8"))


def route(store, call_id: str, dept: str):
    place = load_research().router._local_rows[dept][0]["place_name"]
    s = GrievanceSession(call_id, store=store, plugin=CivicPlugin(lgd=shared_index(newest_pack())))
    s.grant_consent(source="screen")
    r = say(s, f"{place} la kuppai edukkala").routing
    assert r.local_body == dept, f"{place!r} did not resolve to its research body"
    return r


def test_every_review_item_has_a_recorded_decision():
    doc = reviewed()
    for dept, code in {**CONFIRMED, **KIND_CONFLICT}.items():
        pair = doc["pairs"][dept]
        assert (pair["lgd_code"], pair["reviewer"], pair["reviewed_on"]) == (code, REVIEWER, REVIEWED_ON)
    mark = doc["not_a_local_body"][ESCALATION]
    assert (mark["reviewer"], mark["reviewed_on"]) == (REVIEWER, REVIEWED_ON)
    assert ESCALATION not in doc["pairs"]
    assert load_pack(newest_pack()).extras["join_review.json"] == {}, "items are still waiting for review"


@pytest.mark.parametrize(("dept", "code"), sorted(CONFIRMED.items()))
def test_each_confirmed_join_resolves(store, dept, code):
    joined = load_pack(newest_pack()).extras["joins.json"]["joined"][dept]
    assert (joined["lgd_code"], joined["method"]) == (code, "reviewed")
    r = route(store, f"join-{code}", dept)
    assert (r.lgd_code, r.jurisdiction_check, r.jurisdiction_flags) == (code, "matched", ())


def test_sirkali_district_is_corrected_from_lgd():
    rows = load_research().router._local_rows[SIRKALI]
    for row in rows:
        assert row["district"] == "Mayiladuthurai" and row["district_raw"] == "Nagapattinam"
        (fix,) = row["corrections"]
        assert (fix["field"], fix["from"], fix["to"]) == ("district", "Nagapattinam", "Mayiladuthurai")
        assert fix["source"]["name"] == "LGD" and fix["source"]["lgd_code"] == "252791"
    assert reviewed()["pairs"][SIRKALI]["research_correction"] == "district"


@pytest.mark.parametrize(("dept", "code"), sorted(KIND_CONFLICT.items()))
def test_kind_conflict_stays_flagged(store, dept, code):
    pair = reviewed()["pairs"][dept]
    (conflict,) = pair["open_conflicts"]
    assert (conflict["field"], conflict["research"], conflict["lgd"], conflict["status"]) == (
        "kind", "corporation", "municipality", "open")
    r = route(store, f"kind-{code}", dept)
    assert r.lgd_code == code and r.level == "corporation", "routing must keep the research kind"
    assert r.jurisdiction_check == "mismatch" and "kind_conflict_open" in r.jurisdiction_flags
    assert r.status == "review" and "government order" in r.reason


def test_escalation_row_is_never_joined():
    pack = load_pack(newest_pack())
    joins = pack.extras["joins.json"]
    assert ESCALATION not in joins["joined"] and ESCALATION not in pack.extras["join_review.json"]
    assert ESCALATION in joins["not_a_local_body"]
    assert shared_index(newest_pack()).joined_body(ESCALATION) is None

    ulb = {"id": "lgd:ulb:7001", "kind": "municipality", "lgd_code": "7001", "parent": {"district": "Salem"},
           "names": {"official": [{"text": "Regional Director", "lang": "en", "source": "lgd"}]}}
    body = {"department": ESCALATION, "place_name": "Regional Director", "district": "Salem", "level": "municipality"}
    mark = {ESCALATION: {"reviewer": REVIEWER, "reviewed_on": REVIEWED_ON}}
    out = join_research([ulb], [body], {}, mark)
    assert ESCALATION not in out["joined"] and ESCALATION not in out["review"]
    assert ESCALATION in out["not_a_local_body"]
    with pytest.raises(ValueError, match="not a local body"):
        join_research([ulb], [body], {ESCALATION: {"lgd_code": "7001", "reviewer": REVIEWER,
                                                   "reviewed_on": REVIEWED_ON}}, mark)


def test_research_district_audit_reports_every_mismatch():
    """Recomputed here from the research rows and the pack's bodies; the pack's report must equal it."""
    pack = load_pack(newest_pack())
    index = shared_index(newest_pack())
    joined = pack.extras["joins.json"]["joined"]
    expected = {}
    for dept, rows in load_research().router._local_rows.items():
        if dept not in joined:
            continue
        lgd_district = index.body(joined[dept]["lgd_code"]).district
        for row in rows:
            if row["district"] != lgd_district:
                expected[row["id"]] = {"department": dept, "research_district": row["district"],
                                       "lgd_code": joined[dept]["lgd_code"], "lgd_district": lgd_district}
    assert pack.extras["joins.json"]["district_mismatch"] == expected
    assert not any(v["department"] == SIRKALI for v in expected.values()), "Sirkali is corrected"
    rows = [r for rs in load_research().router._local_rows.values() for r in rs]
    assert research_district_mismatches(rows, joined, pack.entries) == expected
