"""Official and recognition names (D048 amendment): a recognition alias never reaches speech or the draft.

Uses a small synthetic pack passed in explicitly, so no live agent or default session changes (D046).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from voice_runtime.workflow.civic.research import CivicPlugin
from voice_runtime.workflow.civic.session import GrievanceSession, goal
from voice_runtime.workflow.civic.vocab.lgd import LgdIndex
from voice_runtime.workflow.civic.vocab.pack import load_pack, official_names, write_pack

from .conftest import say

pytestmark = pytest.mark.layer3

PROV = [{"source": "lgd", "report": "test", "retrieved_on": "2026-11-30", "licence": "LGD-copyright-policy"}]
RECOGNITION_ONLY = "tiruvanmiyur"  # the phonetic key of the official name; matching only
GOALS = [("ask_field", "issue"), ("ask_field", "location"), ("ask_field", "location_landmark"), ("consent", None),
         ("disambiguate", "location"), ("confirm", None), ("closing", None)]


def entry(eid: str, kind: str, code: str, en: str, ta: str, parent: dict, recognition: list[dict]) -> dict:
    return {"id": eid, "kind": kind, "lgd_code": code,
            "names": {"official": [{"text": en, "lang": "en", "source": "lgd"},
                                   {"text": ta, "lang": "ta", "source": "lgd"}],
                      "recognition": recognition},
            "parent": parent, "pronunciation": None, "provenance": PROV}


@pytest.fixture
def lgd(tmp_path: Path) -> LgdIndex:
    chennai = {"district_lgd": "568", "district": "Chennai"}
    entries = [
        entry("lgd:district:568", "district", "568", "Chennai", "சென்னை", {"state_lgd": "33"}, []),
        entry("lgd:ulb:252294", "corporation", "252294", "Greater Chennai Corporation", "பெருநகர சென்னை மாநகராட்சி",
              chennai, []),
        entry("lgd:village:9999", "village", "9999", "Thiruvanmiyur", "திருவான்மியூர்",
              dict(chennai, local_bodies_lgd=["252294"]),
              [{"form": RECOGNITION_ONLY, "rule": "phonetic_key_v1", "derived_from": "Thiruvanmiyur"}]),
    ]
    joins = {"joined": {"Greater Chennai Corporation": {"lgd_code": "252294", "id": "lgd:ulb:252294"}}, "unjoined": {}}
    out = write_pack(tmp_path / "lgd_tn", entries, {"name": "lgd_tn", "version": "test"}, {"joins.json": joins})
    return LgdIndex(load_pack(out))


@pytest.fixture
def session(store, lgd) -> GrievanceSession:
    s = GrievanceSession("call-names", store=store, plugin=CivicPlugin(lgd=lgd))
    s.grant_consent(source="screen")
    return s


def everything_said_or_saved(s: GrievanceSession, store) -> str:
    """The snapshot, every scripted prompt in both languages, and every stored row, as one lowercase text."""
    snap = s.snapshot()
    prompts = [s.fallback_prompt(goal(k, f), lang) for k, f in GOALS for lang in ("ta", "en")]
    return "\n".join([repr(snap), *prompts, json.dumps(store.dump_rows(), ensure_ascii=False, default=str)]).casefold()


def test_a_spelling_variant_resolves_to_the_official_name(session):
    snap = say(session, "Tiruvaanmiyoor la kuppai edukkala")
    cand = next(p for p in snap.place_candidates if p.lgd_code == "9999")
    assert cand.lgd_name == "Thiruvanmiyur"


def test_a_recognition_alias_never_reaches_speech_or_the_draft(session, store, lgd):
    say(session, "Tiruvaanmiyoor la kuppai edukkala")
    text = everything_said_or_saved(session, store)
    assert RECOGNITION_ONLY not in text
    village = lgd.entry("lgd:village:9999")
    assert any(n.casefold() in text for n in official_names(village))


def test_the_place_name_offered_for_speech_is_official(session, lgd):
    snap = say(session, "Tiruvaanmiyoor la kuppai edukkala")
    allowed = {n for e in lgd.pack.entries for n in official_names(e)}
    assert any(p.lgd_name for p in snap.place_candidates), "no LGD name to check"
    for p in snap.place_candidates:
        assert p.lgd_name is None or p.lgd_name in allowed
    for f in snap.speakable_facts:
        if f.key in ("location.lgd", "local_body.lgd"):
            assert all(v in allowed for v in f.labels.values())
