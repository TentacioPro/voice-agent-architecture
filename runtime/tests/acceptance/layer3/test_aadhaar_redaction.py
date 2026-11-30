"""Aadhaar is redacted wherever a caller volunteers it, and nothing else is lost.

Bugs caught: an Aadhaar number spoken as Tamil, Tanglish, or English digit words, or written in
groups, reaches draft fields, speakable facts, stored revisions, or turn traces; or the redaction is so
broad that it also erases a phone number or an EB service connection number the draft needs.
"""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from voice_runtime.workflow.civic.engine import CivicEngine

from .conftest import say

pytestmark = pytest.mark.layer3

# Independent Verhoeff oracle: Aadhaar's last digit is a Verhoeff check digit.
_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def with_check_digit(base11: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(base11)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return base11 + str(_INV[c])


AADHAAR = with_check_digit("23456789012")
EN = "zero one two three four five six seven eight nine".split()
TA = "பூஜ்யம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது".split()
TANG = "poojyam onnu rendu moonu naalu anju aaru ezhu ettu ombodhu".split()


def spoken(words: list[str]) -> str:
    return " ".join(words[int(d)] for d in AADHAAR)


VOLUNTEERED = [  # (id, utterance, the secret as it was said)
    ("digits", f"en aadhaar number {AADHAAR}, ration kadaila arisi tharala", AADHAAR),
    ("grouped", f"ஆதார் எண் {AADHAAR[:4]} {AADHAAR[4:8]} {AADHAAR[8:]} — ரேஷன் கடையில அரிசி தரல", AADHAAR),
    ("en-words", f"My Aadhaar is {spoken(EN)} and the ration shop gave no rice", spoken(EN)),
    ("ta-words", f"ஆதார் நம்பர் {spoken(TA)}, ரேஷன் கடையில அரிசி தரல", spoken(TA)),
    ("tanglish-words", f"aadhaar number {spoken(TANG)}, ration kadaila arisi tharala", spoken(TANG)),
    ("no-keyword", f"ration card la irukku {AADHAAR}, arisi tharala", AADHAAR),
]


def leaks(blob: str, secret: str) -> bool:
    return AADHAAR in re.sub(r"\D", "", blob) or secret in blob


@pytest.mark.parametrize(("kind", "text", "secret"), VOLUNTEERED, ids=[c[0] for c in VOLUNTEERED])
def test_volunteered_aadhaar_is_redacted_everywhere(new_session, store, kind, text, secret):
    snap = say(new_session(f"aadhaar-{kind}"), text)
    assert "aadhaar" in snap.redactions
    fields = json.dumps({k: f.value for k, f in snap.fields.items()}, ensure_ascii=False, default=str)
    facts = json.dumps([f.value for f in snap.speakable_facts], ensure_ascii=False, default=str)
    stored = json.dumps(store.dump_rows(), ensure_ascii=False, default=str)
    for where, blob in (("fields", fields), ("speakable_facts", facts), ("store", stored)):
        assert not leaks(blob, secret), f"Aadhaar leaked into {where}"
    assert snap.next_goal.field != "aadhaar"


def test_turn_traces_on_the_engine_path_hold_no_aadhaar(tmp_path):
    db = tmp_path / "cases.db"
    engine = CivicEngine(db_path=str(db))
    engine.grant_consent("call-trace")
    for _, text, _secret in VOLUNTEERED:
        asyncio.run(engine.turn("call-trace", text))
    dump = json.dumps([list(r) for r in _all_rows(db)], ensure_ascii=False, default=str)
    assert AADHAAR not in re.sub(r"\D", "", dump)
    for words in (EN, TA, TANG):
        assert spoken(words) not in dump


def _all_rows(db):
    import sqlite3

    con = sqlite3.connect(db)
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return [row for t in tables for row in con.execute(f"SELECT * FROM {t}")]  # noqa: S608
    finally:
        con.close()


def test_phone_and_service_connection_numbers_survive(new_session):
    snap = say(
        new_session("survive"),
        "Salem-la en current bill romba adhigama vandhirukku, service connection number 092170045123",
        contact_phone="9876543210",
        service_connection_number="09-217-004-5123",
    )
    assert "aadhaar" not in snap.redactions
    assert snap.fields["contact_phone"].value == "9876543210"
    assert snap.fields["service_connection_number"].value == "09-217-004-5123"
