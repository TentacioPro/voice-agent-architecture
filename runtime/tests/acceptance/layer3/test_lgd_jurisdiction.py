"""Jurisdiction rules over a pinned LGD pack (D048), on a small synthetic pack.

- An urban body with no district never reports `matched`; it is `not_available` and goes to review.
- The panchayat union comes from the local-body hierarchy; where the block report disagrees, the route
  reports `mismatch` and goes to review.
- A village and its own panchayat with the same name are one place. Different places with the same
  name are `ambiguous`, and the result says what would settle it: the district first, then the panchayat.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from voice_runtime.workflow.civic.research import CivicPlugin
from voice_runtime.workflow.civic.session import GrievanceSession
from voice_runtime.workflow.civic.vocab.lgd import LgdIndex
from voice_runtime.workflow.civic.vocab.pack import load_pack, write_pack

from .conftest import say

pytestmark = pytest.mark.layer3

PROV = {"lgd@t": {"source": "lgd", "retrieved_on": "2026-11-30", "licence": "LGD-copyright-policy"}}
D = {"Madurai": "578", "Salem": "584"}


def e(kind: str, code: str, en: str, district: str | None, **parent) -> dict:
    prefix = {"village": "village", "village_panchayat": "pri", "panchayat_union": "pri", "town_panchayat": "ulb"}[kind]
    p = {"district_lgd": D.get(district) if district else None, "district": district, **parent}
    return {"id": f"lgd:{prefix}:{code}", "kind": kind, "lgd_code": code,
            "names": {"official": [{"text": en, "lang": "en", "source": "lgd"}]}, "parent": p, "provenance": ["lgd@t"]}


ENTRIES = [
    e("town_panchayat", "306237", "Gandarvakottai", None),
    e("panchayat_union", "9100", "Melur", "Madurai"),
    e("panchayat_union", "9200", "Omalur", "Salem"),
    # a village and its own panchayat, both called Pudur: one place
    e("village_panchayat", "1001", "Pudur", "Madurai", parent_lgd="9100"),
    e("village", "5001", "Pudur", "Madurai", local_bodies_lgd=["1001"]),
    # Nalur in two districts: ask for the district first
    e("village_panchayat", "1002", "Kallanai", "Madurai", parent_lgd="9100"),
    e("village", "5002", "Nalur", "Madurai", local_bodies_lgd=["1002"]),
    e("village_panchayat", "2002", "Kadayampatti", "Salem", parent_lgd="9200"),
    e("village", "6002", "Nalur", "Salem", local_bodies_lgd=["2002"]),
    # Agaram twice in Madurai under different panchayats: ask for the panchayat
    e("village_panchayat", "1003", "Kottampatti", "Madurai", parent_lgd="9100"),
    e("village", "5003", "Agaram", "Madurai", local_bodies_lgd=["1003"]),
    e("village_panchayat", "1004", "Vellalur", "Madurai", parent_lgd="9100"),
    e("village", "5004", "Agaram", "Madurai", local_bodies_lgd=["1004"]),
    # a village whose block, in the block report, points at another union than its panchayat's parent
    e("village_panchayat", "1005", "Karungalakudi", "Madurai", parent_lgd="9100"),
    e("village", "5005", "Sengulam", "Madurai", local_bodies_lgd=["1005"]),
]
CROSSCHECK = {"village_union_mismatch": {"5005": {"block_lgd": "6300", "unions_from_hierarchy": ["9100"],
                                                   "block_majority_union": "9300"}}}


@pytest.fixture
def plugin(tmp_path: Path) -> CivicPlugin:
    out = write_pack(tmp_path / "lgd_tn", ENTRIES, {"name": "lgd_tn", "version": "jur", "crosscheck": CROSSCHECK},
                     {"joins.json": {"joined": {}}}, compress=True, provenance=PROV)
    return CivicPlugin(lgd=LgdIndex(load_pack(out)))


@pytest.fixture
def session(store, plugin):
    def make(call_id: str) -> GrievanceSession:
        s = GrievanceSession(call_id, store=store, plugin=plugin)
        s.grant_consent(source="screen")
        return s

    return make


def test_an_urban_body_with_no_district_never_reports_matched(session):
    snap = say(session("gap"), "Gandarvakottai la kuppai edukkala")
    assert snap.routing.lgd_code == "306237"
    assert snap.routing.jurisdiction_check == "not_available"
    assert snap.routing.status == "review"


def test_a_union_disagreement_with_the_block_report_is_a_mismatch(session):
    snap = say(session("mismatch"), "Sengulam la kuppai edukkala")
    assert snap.routing.jurisdiction_check == "mismatch"
    assert snap.routing.status == "review"
    assert snap.routing.lgd_parent_code == "9100"  # the union from the hierarchy, never the block's


def test_a_village_and_its_own_panchayat_are_one_place(session):
    snap = say(session("same"), "Pudur la kuppai edukkala")
    assert snap.routing.jurisdiction_check == "matched"
    assert snap.routing.lgd_code == "1001" and snap.routing.lgd_parent_code == "9100"


def test_one_name_in_two_districts_asks_for_the_district(session):
    snap = say(session("districts"), "Nalur la kuppai edukkala")
    assert snap.routing.jurisdiction_check == "ambiguous"
    assert snap.routing.status != "resolved"
    assert snap.routing.disambiguate_by == "district"
    assert {o.district for o in snap.routing.jurisdiction_options} == {"Madurai", "Salem"}


def test_one_name_under_two_panchayats_asks_for_the_panchayat(session):
    snap = say(session("panchayats"), "Agaram la kuppai edukkala")
    assert snap.routing.jurisdiction_check == "ambiguous"
    assert snap.routing.disambiguate_by == "panchayat"
    assert {o.name for o in snap.routing.jurisdiction_options} == {"Kottampatti", "Vellalur"}


def test_an_ambiguous_place_survives_a_reload_from_the_draft_store(store, plugin, session):
    s = session("reload")
    say(s, "Nalur la kuppai edukkala")
    again = GrievanceSession("reload", store=store, plugin=plugin)
    again.grant_consent(source="screen")
    r = again.snapshot().routing
    assert r.jurisdiction_check == "ambiguous" and r.disambiguate_by == "district"
    assert {o.district for o in r.jurisdiction_options} == {"Madurai", "Salem"}
