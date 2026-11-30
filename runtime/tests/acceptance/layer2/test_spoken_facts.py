"""Spoken facts come only from data packs or templates. Place names are spoken only from official names, never
from a recognition alias (D048 amendment).

Bugs caught: an LLM reply names a place, number, or office that is not in the draft's grounding facts; it uses a
colloquial alias the gazetteer accepts ("Kovai" for Coimbatore); it claims a government filing; a template goal
is worded by the LLM. Other places and aliases are read from the research data, not written here, and place
codes are optional.
"""

from __future__ import annotations

import asyncio

import pytest

from voice_runtime.voice.turn.guards import FilingGuard
from voice_runtime.voice.turn.providers import CallerTurn
from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.research import fold, load_research
from voice_runtime.workflow.civic.session import GrievanceSession, TurnEvidence

from .conftest import fill
from .fakes import FakeWorder

pytestmark = pytest.mark.layer2

OPENING = "Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala"


async def _grounded(session: GrievanceSession):
    session.grant_consent("screen")
    snap = await session.apply(TurnEvidence(OPENING), expected_revision=0)
    assert snap.next_goal.speech == "llm", snap.next_goal
    return snap


def _probe():
    return asyncio.run(_grounded(GrievanceSession("probe", store=SQLiteDraftStore(":memory:"))))


def _district(snap) -> str:
    return next(f.value for f in snap.speakable_facts if f.key == "district")


def _alias_of(district: str) -> str:
    """A city-level alias that the gazetteer resolves to the same place but that is not the official name."""
    router = load_research().router
    row = next(d for d in router.districts if d["name"] == district)
    def where(text: str):
        p = router.read(text).place
        return p and (p.district, p.local_body)

    for alias in row.get("aliases", []):
        if alias.isascii() and fold(district) not in fold(alias) and where(alias) == where(district):
            return alias
    pytest.skip(f"the data has no colloquial alias for {district}")


def _other_district(district: str) -> str:
    return next(d["name"] for d in load_research().router.districts if d["name"] != district)


def _spoken_once(make, line: str, level: str = "guided"):
    async def go():
        h = make(level=level, worder=FakeWorder([[(0.0, line)]]))
        snap = await _grounded(h.session)
        out = await h.runner.run_turn(CallerTurn("hmm"))
        return h, snap, out

    return asyncio.run(go())


def _assert_blocked(h, snap, out, word: str):
    heard = " ".join(h.sink.texts())
    assert word.casefold() not in heard.casefold(), f"{word!r} reached the caller: {heard!r}"
    assert out.fallback_used and out.guard is not None and not out.guard.ok
    assert h.sink.texts() and h.sink.played[0][0].source == "fallback"
    assert h.sink.played[0][0].text == h.session.fallback_prompt(h.session.snapshot().next_goal)


def test_an_ungrounded_official_place_is_never_spoken(make):
    probe = _probe()
    other = _other_district(_district(probe))
    h, snap, out = _spoken_once(make, f"Is this near {other} bus stand?")
    _assert_blocked(h, snap, out, other)


def test_a_recognition_alias_of_the_grounded_place_is_never_spoken(make):
    probe = _probe()
    alias = _alias_of(_district(probe))
    h, snap, out = _spoken_once(make, f"{alias.title()} la entha street?")
    _assert_blocked(h, snap, out, alias)


def test_the_official_grounded_name_may_be_spoken(make):
    probe = _probe()
    name = _district(probe)
    h, snap, out = _spoken_once(make, f"{name} la entha street?")
    assert not out.fallback_used and out.source == "llm"
    assert any(name in t for t in h.sink.texts()), "a grounded official name was blocked"


@pytest.mark.parametrize("line", ["Your complaint has been filed with the government.",
                                  "உங்கள் புகார் அரசிடம் பதிவு செய்யப்பட்டது."])
def test_a_filing_claim_is_held(make, line):
    h, snap, out = _spoken_once(make, line)
    assert not h.sink.texts() or h.sink.played[0][0].source == "fallback"
    assert line not in " ".join(h.sink.texts())
    assert out.guard is not None and out.guard.reason == "filing_claim"


def test_the_filing_guard_has_phrases_for_each_launch_language():
    phrases = FilingGuard.from_data().phrases
    assert phrases.get("ta") and phrases.get("en"), "the filing guard has no data for Tamil or English"


def test_an_unlisted_number_is_never_spoken(make):
    h, snap, out = _spoken_once(make, "Call 1913 for help with this.")
    _assert_blocked(h, snap, out, "1913")


def test_the_open_level_keeps_the_same_guards(make):
    probe = _probe()
    other = _other_district(_district(probe))
    h, snap, out = _spoken_once(make, f"{other} la entha street?", level="open")
    _assert_blocked(h, snap, out, other)


def test_template_goals_speak_the_exact_template_without_the_llm(make):
    async def go():
        h = make(worder=FakeWorder([[(0.0, "LLM words.")]]))
        opening = await h.runner.start()
        assert opening.source == "template" and opening.text == h.template()
        snap = await fill(h.session)
        out = await h.runner.run_turn(CallerTurn("hmm"))
        assert h.worder.contracts == [], "the LLM worded a template goal"
        assert out.source == "template" and out.text == h.session.fallback_prompt(snap.next_goal)
        assert h.sink.texts()[-1] == out.text or out.text in "".join(h.sink.texts())

    asyncio.run(go())


def test_the_read_back_names_the_official_place_not_the_callers_alias(make):
    alias = _alias_of(_district(_probe()))

    async def go():
        h = make()
        h.session.grant_consent("screen")
        await h.session.apply(TurnEvidence(f"{alias} Gandhipuram 3rd street-la streetlight eriyala"), expected_revision=0)
        snap = await fill(h.session)
        assert snap.fields["location"].value.split()[0] == alias, "the caller's alias is not in the draft"
        out = await h.runner.run_turn(CallerTurn("hmm"))
        label = next(f.labels[snap.language] for f in snap.speakable_facts if f.key == "local_body")
        assert out.source == "template" and label in out.text
        assert fold(alias) not in fold(out.text)

    asyncio.run(go())
