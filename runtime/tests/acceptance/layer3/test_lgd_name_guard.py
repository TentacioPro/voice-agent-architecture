"""The district-file alias guard and the Hosur correction (D048).

- Data: the district file listed ஓசூர் (Hosur) as an alias of Krishnagiri, so a Tamil-script Hosur
  call routed to Krishnagiri Municipality and reported `matched`. A reviewed correction, with LGD as the
  source, maps that alias to Hosur City Municipal Corporation (LGD 252399).
- Guard: when a district-file alias also names LGD local bodies (any tier: panchayat, union, municipal,
  by official name or recognition alias) and none of them is the body the research mapping gives, the
  route reports `mismatch` and goes to review, never `matched`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from voice_runtime.workflow.civic.research import ASSETS, CORRECTIONS, CivicPlugin
from voice_runtime.workflow.civic.session import GrievanceSession
from voice_runtime.workflow.civic.vocab.lgd import LgdIndex, shared_index
from voice_runtime.workflow.civic.vocab.pack import load_pack, write_pack

from .conftest import say

pytestmark = pytest.mark.layer3

PACKS = ASSETS / "data" / "vocab" / "lgd_tn"
HOSUR = "Hosur City Municipal Corporation"
CBE = "Coimbatore City Municipal Corporation"


def newest_pack() -> Path:
    return max((d for d in PACKS.iterdir() if d.is_dir()), key=lambda d: d.name)


def route(store, plugin: CivicPlugin, call_id: str, text: str):
    s = GrievanceSession(call_id, store=store, plugin=plugin)
    s.grant_consent(source="screen")
    return say(s, text).routing


def test_the_osur_alias_correction_is_recorded_with_lgd_as_the_source():
    fixes = json.loads(CORRECTIONS.read_text("utf-8"))["alias_corrections"]
    (fix,) = [f for f in fixes if f["alias"] == "ஓசூர்"]
    assert (fix["district"], fix["from"], fix["to"]) == ("Krishnagiri", "Krishnagiri Municipality (Grade I)", HOSUR)
    assert fix["source"]["name"] == "LGD" and fix["source"]["lgd_code"] == "252399"


def test_tamil_script_hosur_routes_to_hosur_corporation(store):
    without_pack = route(store, CivicPlugin(), "osur-research", "ஓசூர் குப்பை எடுக்கல")
    assert without_pack.local_body == HOSUR
    r = route(store, CivicPlugin(lgd=shared_index(newest_pack())), "osur-lgd", "ஓசூர் குப்பை எடுக்கல")
    assert (r.local_body, r.lgd_code, r.jurisdiction_check) == (HOSUR, "252399", "matched")


PROV = {"lgd@t": {"source": "lgd", "retrieved_on": "2026-11-30", "licence": "LGD-copyright-policy"}}


def entry(kind: str, code: str, en: str) -> dict:
    prefix = {"corporation": "ulb", "town_panchayat": "ulb", "panchayat_union": "pri"}[kind]
    return {"id": f"lgd:{prefix}:{code}", "kind": kind, "lgd_code": code,
            "names": {"official": [{"text": en, "lang": "en", "source": "lgd"}]},
            "parent": {"district": "Coimbatore"}, "provenance": ["lgd@t"]}


def synthetic(tmp_path: Path, other_kind: str) -> CivicPlugin:
    entries = [entry("corporation", "252653", "Coimbatore"), entry(other_kind, "9001", "Gandhipuram")]
    joins = {"joined": {CBE: {"lgd_code": "252653", "id": "lgd:ulb:252653", "method": "test"}}}
    d = write_pack(tmp_path / other_kind, entries, {"name": "t", "version": "1", "provenance": PROV},
                   {"joins.json": joins}, provenance=PROV)
    return CivicPlugin(lgd=LgdIndex(load_pack(d)))


@pytest.mark.parametrize("other_kind", ["town_panchayat", "panchayat_union"])
def test_an_alias_that_names_another_local_body_goes_to_review(store, tmp_path: Path, other_kind: str):
    plugin = synthetic(tmp_path, other_kind)
    ok = route(store, plugin, f"cbe-{other_kind}", "Coimbatore la kuppai edukkala")
    assert (ok.local_body, ok.jurisdiction_check) == (CBE, "matched")
    r = route(store, plugin, f"gp-{other_kind}", "Gandhipuram la kuppai edukkala")
    assert r.local_body == CBE, "the research mapping still gives the body"
    assert r.jurisdiction_check == "mismatch" and r.status == "review"
    assert "name_names_other_body" in r.jurisdiction_flags
    assert [o.lgd_code for o in r.jurisdiction_options] == ["9001"]
