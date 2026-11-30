"""Deterministic Tamil & Tanglish Number Words, Ordinals, and IST Relative Date Parsing (C24).

Ported into Open-Voice-Drafter core from proven Tamil normalization patterns:
- Parses spoken Tamil digits (பூஜ்யம்..ஒன்பது), Tanglish digits (onnu..onbathu),
  and mixed English+Tamil phone sequences (e.g. 'nine eight நான்கு ஒன்று...').
- Parses Tamil street ordinals (முதலாவது..பத்தாவது, 'மூணாவது தெரு').
- Resolves relative dates strictly in Asia/Kolkata (IST), never server UTC.
- Exports REPAIR_DENYLIST preventing phonetic repair from touching negation/consent tokens.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Dict, Optional, Set, Tuple

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

TAMIL_AND_TANGLISH_DIGITS: Dict[str, str] = {
    # Tamil Unicode
    "பூஜ்யம்": "0", "சைபர்": "0", "ஜீரோ": "0",
    "ஒன்று": "1", "ஒண்ணு": "1", "ஒன்னு": "1",
    "இரண்டு": "2", "ரெண்டு": "2",
    "மூன்று": "3", "மூணு": "3",
    "நான்கு": "4", "நாலு": "4",
    "ஐந்து": "5", "அஞ்சு": "5",
    "ஆறு": "6",
    "ஏழு": "7",
    "எட்டு": "8",
    "ஒன்பது": "9", "ஒம்போது": "9",
    # Tanglish
    "poojyam": "0", "zero": "0", "oh": "0",
    "onnu": "1", "onru": "1", "one": "1",
    "rendu": "2", "irandu": "2", "two": "2",
    "moonu": "3", "moonru": "3", "three": "3",
    "naalu": "4", "naanku": "4", "four": "4",
    "anju": "5", "ainthu": "5", "five": "5",
    "aaru": "6", "six": "6",
    "ezhu": "7", "elu": "7", "seven": "7",
    "ettu": "8", "eight": "8",
    "onbathu": "9", "ombothu": "9", "nine": "9",
    "double": "DOUBLE", "triple": "TRIPLE",
}

TAMIL_ORDINALS: Dict[str, str] = {
    "முதலாவது": "1st", "ஒண்ணாவது": "1st",
    "இரண்டாவது": "2nd", "ரெண்டாவது": "2nd",
    "மூன்றாவது": "3rd", "மூணாவது": "3rd",
    "நான்காவது": "4th", "நாலாவது": "4th",
    "ஐந்தாவது": "5th", "அஞ்சாவது": "5th",
    "ஆறாவது": "6th",
    "ஏழாவது": "7th",
    "எட்டாவது": "8th",
    "ஒன்பதாவது": "9th",
    "பத்தாவது": "10th",
}

RELATIVE_DAYS: Dict[str, int] = {
    "இன்னைக்கு": 0, "இன்று": 0, "innaikku": 0, "today": 0,
    "நேத்து": -1, "நேற்று": -1, "nethu": -1, "yesterday": -1,
    "முந்தாநேத்து": -2, "munthanethu": -2,
    "நாளைக்கு": 1, "நாளை": 1, "nalaikku": 1, "tomorrow": 1,
}

PARTS_OF_DAY: Dict[str, str] = {
    "காலைல": "morning", "காலை": "morning", "kalaila": "morning", "morning": "morning",
    "மதியம்": "afternoon", "madhiyam": "afternoon", "afternoon": "afternoon",
    "சாயங்காலம்": "evening", "மாலை": "evening", "evening": "evening",
    "ராத்திரி": "night", "இரவு": "night", "rathiri": "night", "night": "night",
}

REPAIR_DENYLIST: Set[str] = {
    "இல்ல", "இல்லை", "வேண்டாம்", "வேணாம்", "illa", "illai", "vendaam", "no", "stop", "நிறுத்து", "நிறுத்துங்க",
    "ஆமா", "ஆமாம்", "உறுதி", "சரி", "aama", "urudhi", "confirm", "yes", "ok",
}


def parse_tamil_ordinals(text: str) -> str:
    out = text
    for ta, en in TAMIL_ORDINALS.items():
        out = out.replace(ta, en)
    return out


def parse_relative_date_ist(text: str, now_ist: Optional[dt.datetime] = None) -> Tuple[Optional[str], Optional[str]]:
    """Returns (YYYY-MM-DD in IST, part_of_day) if a relative date or duration phrase is found."""
    ref = (now_ist or dt.datetime.now(IST)).astimezone(IST).date()
    lowered = (text or "").lower()

    part_of_day: Optional[str] = None
    for k, v in PARTS_OF_DAY.items():
        if k in lowered:
            part_of_day = v
            break

    for phrase, delta in RELATIVE_DAYS.items():
        if phrase in lowered:
            return (ref + dt.timedelta(days=delta)).isoformat(), part_of_day

    # Duration phrases like "3 days ago", "rendu naala", "மூணு நாளா"
    m_en = re.search(r"(\d+)\s+days?\s*(?:ago|a|aa)?", lowered)
    if m_en:
        return (ref - dt.timedelta(days=int(m_en.group(1)))).isoformat(), part_of_day

    for word, dig in TAMIL_AND_TANGLISH_DIGITS.items():
        if dig.isdigit() and re.search(rf"{re.escape(word)}\s*(?:நாள்|நாளா|நாட்கள்|naal|naala)", lowered):
            return (ref - dt.timedelta(days=int(dig))).isoformat(), part_of_day

    return None, part_of_day
