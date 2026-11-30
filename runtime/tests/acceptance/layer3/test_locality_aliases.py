"""Aksharantar Tamil-script aliases for the research gazetteer's localities (D048), against the newest pack.

- The district file's localities (sub-areas such as Coimbatore's Peelamedu) gain Tamil-script aliases by
  the same rule as LGD places, each citing its pairs and their licensed sources.
- They are candidate vocabulary, so they live in the pack and change routing only when a pack is passed
  in (D046). Without a pack, a Tamil-script locality name finds nothing new.
- A Tamil form that fits a locality and LGD places in other districts is `ambiguous`, and the agent asks
  for the district; the locality's option is the research body for its district.
- A Tamil form that fits only the locality routes to that research body.
"""

from __future__ import annotations

import pytest

from voice_runtime.workflow.civic.research import ASSETS, CivicPlugin, load_research
from voice_runtime.workflow.civic.session import GrievanceSession
from voice_runtime.workflow.civic.vocab.lgd import name_key, shared_index
from voice_runtime.workflow.civic.vocab.pack import load_pack

from .conftest import say

pytestmark = pytest.mark.layer3

PACKS = ASSETS / "data" / "vocab" / "lgd_tn"
CBE = "Coimbatore City Municipal Corporation"


def newest_pack():
    return max((d for d in PACKS.iterdir() if d.is_dir()), key=lambda d: d.name)


def localities() -> list[dict]:
    return load_pack(newest_pack()).extras["locality_aliases.json"]["localities"]


def route(store, call_id: str, text: str, pack: bool = True):
    plugin = CivicPlugin(lgd=shared_index(newest_pack())) if pack else CivicPlugin()
    s = GrievanceSession(call_id, store=store, plugin=plugin)
    s.grant_consent(source="screen")
    return say(s, f"{text} குப்பை எடுக்கல").routing


def test_peelamedu_locality_has_tamil_aliases_with_licensed_sources():
    pack = load_pack(newest_pack())
    (loc,) = [x for x in localities() if (x["district"], x["name"]) == ("Coimbatore", "peelamedu")]
    assert name_key("பீளமேடு") in {name_key(a["form"]) for a in loc["aliases"]}
    for a in loc["aliases"]:
        assert a["rule"] == "aksharantar_words_v1" and a["pairs"]
        for p in a["pairs"]:
            ref = f"{p['source']}@{pack.extras['locality_aliases.json']['retrieved_on']}"
            assert pack.manifest["provenance"][ref]["licence"]


def test_a_tamil_form_on_a_locality_and_other_places_asks_for_the_district(store):
    r = route(store, "peelamedu-ta", "பீளமேடு")
    assert r.jurisdiction_check == "ambiguous" and r.disambiguate_by == "district"
    by_district = {o.district: o for o in r.jurisdiction_options}
    assert by_district["Coimbatore"].lgd_code == shared_index(newest_pack()).joined_body(CBE).lgd_code
    assert {"Kallakurichi", "Erode"} <= set(by_district)


def test_a_tamil_form_that_fits_only_the_locality_routes_to_its_research_body(store):
    index = shared_index(newest_pack())
    router = load_research().router
    solo = [(x, a["form"]) for x in localities() for a in x["aliases"] if not a.get("ambiguous_with")]
    assert solo, "no locality alias fits one place only"
    for loc, form in solo:
        body = router._primary_local_body(loc["district"]).local_body
        r = route(store, f"solo-{form}", form)
        assert r.local_body == body, (form, loc)
        joined = index.joined_body(body)
        if joined is not None:
            assert (r.lgd_code, r.jurisdiction_check) == (joined.lgd_code, "matched"), form


def test_without_a_pack_locality_aliases_change_nothing(store):
    assert route(store, "peelamedu-nopack", "பீளமேடு", pack=False).local_body is None
