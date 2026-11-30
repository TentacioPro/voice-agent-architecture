"""A caller who has half-confirmed hears what is still needed, not the whole read-back again, and a caller who
says thanks after the receipt hears a goodbye, not the receipt again (heard as a loop in the 30 Nov demo call)."""

import asyncio

from voice_runtime.voice.turn.providers import CallerTurn
from voice_runtime.workflow.civic.session import goal

from .conftest import fill, seal_word


def test_after_a_screen_tap_the_agent_asks_for_the_spoken_word_not_the_read_back(make):
    async def go():
        h = make()
        snap = await fill(h.session)
        readback = h.session.fallback_prompt(goal("confirm"))
        out = await h.runner.screen_action("confirm", snap.revision)
        assert out.text != readback and out.text == h.template()
        assert seal_word(h.session) in out.text

    asyncio.run(go())


def test_after_one_spoken_confirm_the_agent_asks_once_more_not_the_read_back(make):
    async def go():
        h = make()
        await fill(h.session)
        readback = h.session.fallback_prompt(goal("confirm"))
        out = await h.runner.run_turn(CallerTurn(seal_word(h.session)))
        assert not h.session.snapshot().confirmation.sealed
        assert out.text != readback and out.text == h.template()

    asyncio.run(go())


def test_thanks_after_the_receipt_gets_a_goodbye_not_the_receipt_again(make):
    async def go():
        h = make()
        snap = await fill(h.session)
        await h.runner.screen_action("confirm", snap.revision)
        receipt = await h.runner.run_turn(CallerTurn(seal_word(h.session)))
        assert receipt.sealed and h.session.draft_id in receipt.text
        bye = await h.runner.run_turn(CallerTurn("thanks"))
        assert bye.goal == "closing" and h.session.draft_id not in bye.text
        assert len(bye.text) < len(receipt.text) / 2

    asyncio.run(go())
