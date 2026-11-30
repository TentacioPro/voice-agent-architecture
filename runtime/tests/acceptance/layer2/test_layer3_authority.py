"""Consent and screen confirmations come only from Layer 3.

Bugs caught: `voice/agents/civic.py` keeps its own consent list, which grants consent on "சொல்லுங்க"; it counts
screen confirmations itself and sends a tap as the spoken word "உறுதி", so a tap counts as speech; an LLM
reading can carry a consent answer.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

import voice_runtime.voice as voice_pkg
from voice_runtime.voice.turn.providers import CallerTurn

from .conftest import fill, seal_word
from .fakes import FakeReader

pytestmark = pytest.mark.layer2


def test_a_go_ahead_word_is_not_consent_through_the_runner(make):
    async def go():
        h = make()
        for word in h.session.locale_cfg["consent_words"]["go_ahead"]:
            out = await h.runner.run_turn(CallerTurn(word))
            assert h.session.snapshot().consent == "pending", f"{word!r} granted consent"
            assert out.goal == "consent" and out.source == "template" and out.text == h.template()

    asyncio.run(go())


def test_a_clear_yes_grants_consent_through_layer3(make):
    async def go():
        h = make()
        yes = h.session.locale_cfg["consent_words"]["yes"][0]
        out = await h.runner.run_turn(CallerTurn(yes))
        snap = h.session.snapshot()
        assert snap.consent == "granted" and snap.draft_id
        assert out.goal == snap.next_goal.kind != "consent"

    asyncio.run(go())


def test_an_llm_reading_never_answers_consent(make):
    async def go():
        h = make(reader=FakeReader([{"consent": "granted", "issue": "streetlight not burning"}]))
        out = await h.runner.run_turn(CallerTurn("hmm streetlight"))
        assert h.reader.calls == [], "the LLM reading ran before consent"
        assert h.session.snapshot().consent == "pending"
        assert out.goal == "consent" and out.source == "template" and out.text == h.template()

    asyncio.run(go())


def test_screen_consent_goes_through_layer3(make):
    async def go():
        h = make()
        out = await h.runner.screen_action("consent", 0)
        snap = h.session.snapshot()
        assert snap.consent == "granted" and snap.draft_id
        assert out.goal == snap.next_goal.kind

    asyncio.run(go())


def test_two_screen_taps_count_once_and_a_tap_is_never_speech(make):
    async def go():
        h = make()
        snap = await fill(h.session)
        await h.runner.screen_action("confirm", snap.revision)
        out = await h.runner.screen_action("confirm", snap.revision)
        now = h.session.snapshot()
        assert (now.confirmation.screen, now.confirmation.spoken) == (1, 0), now.confirmation
        assert not now.confirmation.sealed
        assert out.source == "template" and out.text == h.template(now)
        sealed = await h.runner.run_turn(CallerTurn(seal_word(h.session)))
        assert h.session.snapshot().confirmation.sealed and sealed.sealed

    asyncio.run(go())


def test_the_voice_package_keeps_no_consent_or_confirmation_rules():
    banned = ("CONSENT_YES", "CONSENT_NO", "def consent_answer", "SEAL_EXACT", "seal_near_miss",
              "screen_confirm_revision", "grant_consent(self.call_id)", '"உறுதி")')
    root = Path(voice_pkg.__file__).parent
    hits = [f"{p.relative_to(root)}: {b}" for p in root.rglob("*.py") for b in banned
            if b in p.read_text(encoding="utf-8")]
    assert hits == [], "Layer 2 still decides consent or confirmation itself:\n" + "\n".join(hits)
