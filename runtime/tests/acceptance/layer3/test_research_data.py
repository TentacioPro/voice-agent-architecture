"""The Tamil Nadu research data is imported as versioned Layer 3 data with provenance (D039).

Bugs caught: the imported files drift from the pinned NammaKural commits; district names stay
unnormalized (47 values for 38 districts); an unconfirmed route or channel, or a row whose source
page belongs to another district, is acted on instead of going to review.
"""

from __future__ import annotations

import hashlib
import json
import re

import pytest

from voice_runtime.workflow.civic.research import DATA_DIR, Place, load_research

pytestmark = pytest.mark.layer3

SOURCES = {
    "intent_routing.json": (
        "b532d8c25347f326cd9f2a57e1210137c35e52f7",
        "docs/research/2026-11-29-tn-intent-routing-draft.json",
        "d371e6d585003f769060f383468648d7266340707a4272651b927cec083169b2",
    ),
    "channels.json": (
        "d6a7928f0300770f8b6e7f8e3b58b78750598d58",
        "docs/research/2026-11-29-tn-channels-draft.json",
        "0bbb370f35774df7cf28b4b024686b33d42f81e77d68dbb75515f6bcb1e82b75",
    ),
}
DISTRICTS_38 = {
    "Ariyalur", "Chengalpattu", "Chennai", "Coimbatore", "Cuddalore", "Dharmapuri", "Dindigul", "Erode",
    "Kallakurichi", "Kancheepuram", "Kanniyakumari", "Karur", "Krishnagiri", "Madurai", "Mayiladuthurai",
    "Nagapattinam", "Namakkal", "Nilgiris", "Perambalur", "Pudukkottai", "Ramanathapuram", "Ranipet", "Salem",
    "Sivaganga", "Tenkasi", "Thanjavur", "Theni", "Thoothukudi", "Tiruchirappalli", "Tirunelveli", "Tirupathur",
    "Tiruppur", "Tiruvallur", "Tiruvannamalai", "Tiruvarur", "Vellore", "Viluppuram", "Virudhunagar",
}


@pytest.fixture(scope="module")
def manifest():
    return json.loads((DATA_DIR / "MANIFEST.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def data():
    return load_research()


def test_manifest_pins_each_source(manifest):
    files = {f["file"]: f for f in manifest["files"]}
    assert set(files) == set(SOURCES)
    for name, (commit, path, sha) in SOURCES.items():
        f = files[name]
        assert f["repo"] == "https://github.com/TentacioPro/NammaKural"
        assert f["branch"] == "voice/grievance-e2e-flow-v1"
        assert (f["commit"], f["path"], f["source_sha256"]) == (commit, path, sha)
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", f["checked_on"])
        assert f["imported_on"] == "2026-11-30"
        assert f["transforms"], name
        assert hashlib.sha256((DATA_DIR / name).read_bytes()).hexdigest() == f["output_sha256"], name


def test_districts_are_normalized_to_tamil_nadus_38(data):
    named = [c for c in data.channels if c["district"] is not None]
    assert {c["district"] for c in named} == DISTRICTS_38
    assert len({c["district_raw"] for c in named}) == 47
    assert sum(1 for c in data.channels if c["district"] is None) == 44
    assert all("district_raw" in c for c in data.channels)
    theni = [c for c in data.channels if c["district_raw"] == "Theni-Allinagaram"]
    assert len(theni) == 6 and {c["district"] for c in theni} == {"Theni"}


def test_unconfirmed_and_mismatched_rows_go_to_review(data):
    assert sum(1 for c in data.channels if not c["confirmed"]) == 35
    assert all(c["review"] for c in data.channels if not c["confirmed"])
    # A district row whose source page is another district's nic.in site is unverified for its own district.
    # 26 "Monday grievance day" rows cite tiruvallur.nic.in for every other district.
    def other_district_site(c) -> bool:
        m = re.match(r"https?://(?:www\.)?([a-z]+)\.nic\.in", c["source_url"])
        own = re.sub(r"[^a-z]", "", (c["district"] or "").lower())
        return bool(m and c["district"] and m.group(1)[:5] != own[:5] and own[:5] not in m.group(1))

    expected = {c["id"] for c in data.channels if other_district_site(c)}
    assert len(expected) == 26
    flagged = {c["id"] for c in data.channels if "source_mismatch" in c["review_reasons"]}
    assert flagged == expected
    assert all(c["review"] for c in data.channels if c["id"] in flagged)


def test_unconfirmed_routes_are_marked(data):
    routes = [r for i in data.intents for r in i["routes"]]
    unconfirmed = [r for r in routes if not r["confirmed"]]
    assert len(unconfirmed) == 17
    assert not any("UNCONFIRMED" in r["department"] for r in routes)


def test_unknown_required_flags_stay_unknown(data):
    fields = [f for c in data.contracts for f in c["fields"]]
    assert len(fields) == 132
    assert sum(1 for f in fields if f["required"] == "unknown") == 60


def test_no_schema_ever_asks_for_aadhaar(data):
    asks = [a["slot"] for i in data.intents for a in i["ask"]]
    assert not any("aadhaar" in s.lower() for s in asks)


SAMPLE_PLACES = [
    Place(district="Coimbatore", local_body="Coimbatore City Municipal Corporation", area_type="corporation"),
    Place(district="Chennai", local_body="Greater Chennai Corporation", area_type="gcc"),
    Place(district="Krishnagiri", local_body="Krishnagiri Municipality (Grade I)", area_type="municipality"),
    Place(district="Thanjavur", local_body="Thanjavur district (village panchayat)", area_type="village_panchayat"),
    Place(district="Cuddalore", local_body="Cuddalore district (town panchayat)", area_type="town_panchayat"),
]


@pytest.mark.parametrize("place", SAMPLE_PLACES, ids=[p.area_type for p in SAMPLE_PLACES])
def test_a_resolved_route_rests_only_on_confirmed_data(data, place):
    for intent in data.intents:
        r = data.router.route_for(intent["intent"], place)
        if r.status == "resolved":
            assert r.confirmed, (intent["intent"], place.area_type)
            for ref in r.source:
                if ref.file == "channels.json":
                    row = data.channel_by_id[ref.record_id]
                    assert row["confirmed"] and not row["review"], ref
        assert r.lgd_code is None and r.jurisdiction_check == "not_available"


def test_village_drainage_goes_to_review(data):
    r = data.router.route_for("drainage_sewage_overflow", SAMPLE_PLACES[3])
    assert r.status == "review"
    assert "unconfirmed" in r.reason
