"""Routing against the real candidate LGD pack (D048). The pack is passed in explicitly; nothing live uses it."""

from __future__ import annotations

import pytest

from voice_runtime.workflow.civic.research import ASSETS, CivicPlugin
from voice_runtime.workflow.civic.session import GrievanceSession
from voice_runtime.workflow.civic.vocab.lgd import shared_index

from .conftest import say

pytestmark = pytest.mark.layer3

PACK = ASSETS / "data" / "vocab" / "lgd_tn" / "2026-11-30"


def plugin() -> CivicPlugin:
    return CivicPlugin(lgd=shared_index(PACK))


def route(store, call_id: str, text: str):
    s = GrievanceSession(call_id, store=store, plugin=plugin())
    s.grant_consent(source="screen")
    return say(s, text).routing


@pytest.mark.parametrize("form", ["Thiruvanmiyur Chennai", "Tiruvanmiyur Chennai", "திருவான்மியூர் சென்னை"])
def test_thiruvanmiyur_in_chennai_is_gcc_in_every_form(store, form):
    """Locality resolution is open: the neighbourhood resolves only to its urban body, GCC."""
    r = route(store, f"tv-{form}", f"{form} la kuppai edukkala")
    assert (r.lgd_code, r.jurisdiction_check) == ("252294", "matched")


@pytest.mark.parametrize(("place", "code"), [("Hosur", "252399"), ("Tambaram", "252319"), ("Tiruppur", "252621"),
                                             ("Ambur", "252391")])
def test_known_towns_resolve_to_their_lgd_body(store, place, code):
    r = route(store, f"town-{place}", f"{place} la kuppai edukkala")
    assert (r.lgd_code, r.jurisdiction_check) == (code, "matched")


@pytest.mark.parametrize(("said", "not_code"), [
    ("Tiruvannamalai", "252294"),  # sounds like Thiruvanmiyur; not GCC
    ("Tirupathur", "252621"),  # not Tiruppur
    ("Thiruvarur", "252273"),  # not Tiruvallur
    ("Ambattur", "252391"),  # not Ambur
])
def test_similar_sounding_places_do_not_match(store, said, not_code):
    """A guard: the place resolves somewhere, and never to the code of the place it sounds like."""
    r = route(store, f"sim-{said}", f"{said} la kuppai edukkala")
    assert r.local_body is not None, "the place did not resolve at all"
    assert r.lgd_code != not_code


def test_gandarvakottai_town_panchayat_has_no_district_and_goes_to_review(store):
    r = route(store, "gap", "Gandarvakottai la kuppai edukkala")
    assert r.lgd_code == "306237"
    assert r.jurisdiction_check == "not_available" and r.status == "review"
