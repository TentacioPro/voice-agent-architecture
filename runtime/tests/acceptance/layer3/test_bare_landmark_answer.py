"""A bare reply to the landmark question fills the landmark, so the call moves on (seen looping on a live call)."""

import asyncio

from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.session import GrievanceSession, TurnEvidence


def test_a_bare_reply_to_the_landmark_question_fills_it(tmp_path):
    async def run():
        s = GrievanceSession("c1", store=SQLiteDraftStore(str(tmp_path / "d.db")), agent_version="x", language="ta-IN")
        s.answer_consent("சரி")
        first = await s.apply(TurnEvidence("அண்ணா நகர் டவர் பார்க் பின்னாடி தெருவிளக்கு எரியல"), expected_revision=s.revision)
        assert (first.next_goal.kind, first.next_goal.field) == ("ask_field", "location_landmark")
        after = await s.apply(TurnEvidence("அண்ணா நகர் டவர் பார்க்"), expected_revision=s.revision)
        assert after.fields["location_landmark"].value == "அண்ணா நகர் டவர் பார்க்"
        assert after.next_goal.field != "location_landmark"

    asyncio.run(run())


def test_an_issue_read_only_by_the_llm_keeps_the_callers_words_as_its_detail(tmp_path):
    async def run():
        s = GrievanceSession("c2", store=SQLiteDraftStore(str(tmp_path / "d.db")), agent_version="x", language="ta-IN")
        s.answer_consent("சரி")
        said = "அதுதான் சொன்னேனே ஸ்ட்ரீட்ல தெரியல"  # speech-to-text garbled the issue words
        snap = await s.apply(TurnEvidence(said, slot_readings={"issue": "தெருவிளக்கு எரியல", "location": "அண்ணா நகர்"}),
                             expected_revision=s.revision)
        assert snap.fields["issue_detail"].value == said
        assert snap.next_goal.field != "issue_detail"

    asyncio.run(run())


def test_a_spoken_yes_or_no_answers_the_contact_consent_question(tmp_path):
    async def run():
        s = GrievanceSession("c3", store=SQLiteDraftStore(str(tmp_path / "d.db")), agent_version="x", language="ta-IN")
        s.answer_consent("சரி")
        for _ in range(8):  # answer whatever is asked until contact consent comes up
            snap = s.snapshot()
            if snap.next_goal.field == "contact_consent":
                break
            answers = {"issue": "தெருவிளக்கு எரியல", "location": "அண்ணா நகர்"}
            await s.apply(TurnEvidence("அண்ணா நகர் டவர் பார்க் பின்னாடி தெருவிளக்கு எரியல", slot_readings=answers),
                          expected_revision=s.revision)
            await s.apply(TurnEvidence("டவர் பார்க் கேட்"), expected_revision=s.revision)
        assert s.snapshot().next_goal.field == "contact_consent"
        after = await s.apply(TurnEvidence("வேண்டாம்"), expected_revision=s.revision)
        assert after.fields["contact_consent"].value == "no"
        assert after.next_goal.field != "contact_consent"

    asyncio.run(run())
