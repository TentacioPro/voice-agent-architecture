"""LLM understanding for the civic flow: free speech -> a structured reading the deterministic engine can validate.

Owner's question after the first human call: "with all these libraries, why no true speech?" The ears and mouth
are real (Sarvam STT/TTS, barge-in); understanding was keyword lists, and natural phrasing broke them (a measured
10-phrase probe lost the problem or the place in 7). This module asks an LLM to *read* the caller, never to *decide*:

- it returns JSON only: problem category from a closed list, the place exactly as said, duration, a meta intent;
- code rebuilds one plain complaint line from that JSON in the vocab's own words, and the existing NLU, gazetteer
  and flow engine validate it: an unknown category or place is dropped, the office comes from the taxonomy;
- it never runs on consent, read-back or seal turns, so it can't grant consent or count a confirmation (I2);
- any failure (no key, timeout, bad JSON) returns None and the call goes on exactly as before.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Dict, Optional

import httpx

log = logging.getLogger("civic-understand")

URL = "https://api.sarvam.ai/v2/chat/completions"
CATEGORIES = {
    "street_lighting": "street lamp or lamp pole on a public road (NOT a power cut in homes: that is null)",
    "water_supply": "no drinking water, low pressure, pipe leak, dirty water",
    "road_damage": "pothole, broken road, damaged footpath",
    "drainage_sewage": "drain or sewage blocked, overflowing, mosquitoes from drains",
    "waste_management": "garbage not collected, dumping",
    "public_safety_non_emergency": "fallen tree (no live wire), stray animals, encroachment",
}
# words the deterministic NLU already knows for each category (from the vocab pack), used to rebuild the line
CATEGORY_WORDS = {
    "street_lighting": "தெருவிளக்கு எரியல",
    "water_supply": "தண்ணீர் வரல",
    "road_damage": "சாலை பள்ளம்",
    "drainage_sewage": "சாக்கடை அடைப்பு",
    "waste_management": "குப்பை எடுக்கல",
    "public_safety_non_emergency": "",
}
META = ("help", "greeting", "hear_check", "human", "goodbye", "off_topic", "complaint", "unclear")

SYSTEM = (
    "You read what a caller said to a Tamil Nadu civic complaint helpline (Tamil, Tanglish or English, from "
    "speech-to-text, may have errors). Return ONLY a JSON object, no prose:\n"
    '{"intent": one of ' + json.dumps(list(META)) + ",\n"
    ' "category": one of ' + json.dumps(list(CATEGORIES)) + " or null,\n"
    ' "place": the area / street / landmark copied from the caller words in the same script, without extra words like "near" or "pakkathula", or null,\n'
    ' "duration_days": integer or null}\n'
    "Rules: never invent a place, number or office that was not said. A category needs a problem the caller "
    "states (not working, broken, not coming, overflowing, not collected...). A road, street or building named only "
    "as part of the location is NOT a problem: category null. If unsure of the category, use null. "
    "Categories: " + "; ".join(f"{k} = {v}" for k, v in CATEGORIES.items())
)

_JSON = re.compile(r"\{.*\}", re.S)


def enabled(cfg: Dict[str, Any]) -> bool:
    u = cfg.get("understanding") or {}
    return bool(u.get("llm")) and bool(os.environ.get("SARVAM_API_KEY"))


async def read(text: str, cfg: Dict[str, Any], client: Optional[httpx.AsyncClient] = None) -> Optional[Dict[str, Any]]:
    """The LLM's reading of one caller turn, validated to the schema; None on any failure."""
    u = cfg.get("understanding") or {}
    key = os.environ.get("SARVAM_API_KEY")
    if not key or not text.strip():
        return None
    body = {"model": u.get("model", "sarvam-105b"), "temperature": 0, "max_tokens": 160, "reasoning_effort": "none",
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text[:400]}]}
    t0 = time.perf_counter()
    own = client is None
    client = client or httpx.AsyncClient()
    try:
        r = await client.post(URL, json=body, headers={"api-subscription-key": key}, timeout=float(u.get("timeout_s", 3.0)))
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"] or ""
        m = _JSON.search(content)
        raw = json.loads(m.group(0)) if m else {}
    except Exception as e:  # never break the call over understanding
        log.warning("understanding failed: %s", type(e).__name__)
        return None
    finally:
        if own:
            await client.aclose()
    out = {
        "intent": raw.get("intent") if raw.get("intent") in META else "unclear",
        "category": raw.get("category") if raw.get("category") in CATEGORIES else None,
        "place": _clean_place(raw.get("place")),
        "duration_days": raw.get("duration_days") if isinstance(raw.get("duration_days"), int) and 0 < raw["duration_days"] < 400 else None,
        "ms": round((time.perf_counter() - t0) * 1000),
    }
    return out


def _clean_place(p: Any) -> Optional[str]:
    if not p or not isinstance(p, str):
        return None
    p = re.sub(r"[^\w\s,.'\-஀-௿]", " ", p).strip()
    return p[:80] or None


def rebuild(reading: Dict[str, Any]) -> Optional[str]:
    """One plain complaint line in words the deterministic NLU knows. None when there is nothing to add."""
    parts = []
    if reading.get("place"):
        parts.append(reading["place"])
    if reading.get("category"):
        parts.append(CATEGORY_WORDS.get(reading["category"], ""))
    if reading.get("duration_days"):
        parts.append(f"{reading['duration_days']} நாளா")
    line = " ".join(p for p in parts if p).strip()
    return line or None


_GENERIC_PLACES = {"our street", "my street", "street", "our area", "area", "here", "there", "near my house", "தெரு", "எங்க தெரு"}


def _district_names() -> set:
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "workflow" / "civic" / "assets" / "data" / "geo" / "tn_38_districts.json"
    try:
        return {d["name"].lower() for d in json.loads(p.read_text(encoding="utf-8"))["districts"]}
    except Exception:
        return set()


_DISTRICTS = _district_names()


def grounded(place: str, said: str) -> bool:
    """The place must come from the caller's own words: every Latin word of 3+ letters appears in what was said,
    and a Tamil-script place appears as written. Blocks a model inventing a locality."""
    p, s = place.lower(), said.lower()
    latin = re.findall(r"[a-z]{3,}", p)
    tamil = re.findall(r"[\u0B80-\u0BFF]+", place)
    if not latin and not tamil:
        return False
    return all(w in s for w in latin) and all(t in said for t in tamil)


# Evidence that a problem was stated at all. The model named a category for "... bridge-ku keezha ulla road" (a place
# only; golden live-13), so an LLM category is accepted only when the caller's own words carry one of these cues.
_PROBLEM_CUES = re.compile(
    r"eriyal|எரியல|எரியவில்ல|varal|வரல|வரவில்ல|illa|இல்ல|kedaikal|kidaikal|கிடைக்கல|broke|broken|damage|odanj|உடைஞ்|"
    r"உடைந்|kuzhi|குழி|பள்ள|pothole|overflow|நிரம்பி|ஓடுது|odudhu|oduthu|adaip|அடைப்|block|edukkal|எடுக்கல|"
    r"smell|நாற்ற|leak|ஒழுகு|kasiv|கசிவ|vizhun|விழுந்|விழுந்து|fell|fallen|problem|பிரச்சன|not working|work aagal|"
    r"தேங்கி|thengi|mosquito|கொசு|dirty|அழுக்கு|stray|நாய்|thollai|தொல்லை|aachu|ஆச்சு|naala|நாளா|days|week|month",
    re.I)


def problem_cue(said: str) -> bool:
    return bool(_PROBLEM_CUES.search(said or ""))


def generic_place(v: Any) -> bool:
    t = str(v or "").strip().lower()
    return not t or t in _GENERIC_PLACES or t in _DISTRICTS


def hints_from(reading: Optional[Dict[str, Any]], said: str, known: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Slot hints for the orchestrator from an LLM reading. `known` = slots the keyword NLU and earlier turns have.
    Only fills gaps; replaces a place only when the known one is generic (a district or "our street")."""
    if not reading or reading.get("intent") not in ("complaint", "unclear"):
        return None
    h: Dict[str, Any] = {}
    if reading.get("category") and not known.get("category") and problem_cue(said):
        h["category"] = reading["category"]
    place = reading.get("place")
    if place and grounded(place, said):
        if not known.get("location_address"):
            h["location_address"] = place
        elif generic_place(known.get("location_address")) and place.lower() != str(known["location_address"]).lower():
            h["location_address"] = place
            h["_override"] = ["location_address"]
    if reading.get("duration_days") and not known.get("duration"):
        d = reading["duration_days"]
        h["duration"] = f"{d} நாளா" if d > 1 else "1 நாளா"
    return h or None
