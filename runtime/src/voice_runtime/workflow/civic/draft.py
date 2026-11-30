"""Grievance draft generator: the caller's facts -> a bilingual, officer-ready petition + how to submit it.

Deterministic on purpose (Code > LLM, honesty rules): every sentence is a template filled only with slots the
caller gave or the resolver derived. Nothing is invented: an unknown field is written as "not given", never
guessed. The citizen's own words are kept verbatim in a separate section.

Replaces build 5's `generate_formal_petition`, which dropped the locality ("Tower Park Back Side" without
"Anna Nagar"), left raw durations ("ரெண்டு நாளா") and put English category names in the Tamil subject.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

CATEGORY = {
    "street_lighting": ("Streetlight not working", "தெருவிளக்கு எரியவில்லை"),
    "water_supply": ("Drinking water supply problem", "குடிநீர் விநியோக பிரச்சனை"),
    "road_damage": ("Damaged road / pothole", "சாலை சேதம் / பள்ளம்"),
    "drainage_sewage": ("Drainage or sewage overflow", "கழிவுநீர் / சாக்கடை பிரச்சனை"),
    "waste_management": ("Garbage not collected", "குப்பை அகற்றப்படவில்லை"),
    "public_safety_non_emergency": ("Public safety hazard (non-emergency)", "பொது பாதுகாப்பு அபாயம்"),
}

SLOT_LABELS = {
    "category": ("Problem", "பிரச்சனை"),
    "location_address": ("Place", "இடம்"),
    "issue_description": ("Your words", "உங்கள் வார்த்தைகள்"),
    "duration": ("Since", "எத்தனை நாளாக"),
    "ward": ("Ward", "வார்டு"),
    "zone": ("Zone", "மண்டலம்"),
    "district": ("District", "மாவட்டம்"),
    "jurisdiction": ("Local body", "உள்ளாட்சி"),
    "target_agency": ("Office", "அலுவலகம்"),
    "caller_name": ("Name", "பெயர்"),
    "contact_phone": ("Phone", "தொலைபேசி"),
}

_NUM = {"ஒரு": 1, "ஒன்று": 1, "ரெண்டு": 2, "இரண்டு": 2, "மூணு": 3, "மூன்று": 3, "நாலு": 4, "நான்கு": 4, "அஞ்சு": 5,
        "ஐந்து": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "பத்து": 10, "oru": 1, "rendu": 2, "moonu": 3, "naalu": 4,
        "anju": 5, "aaru": 6, "ezhu": 7, "ettu": 8, "pathu": 10, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_UNIT = [("வாரம்", "week", 7), ("week", "week", 7), ("மாசம்", "month", 30), ("மாதம்", "month", 30), ("month", "month", 30),
         ("நாள்", "day", 1), ("நாளா", "day", 1), ("naal", "day", 1), ("day", "day", 1)]


def normalise_duration(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    """"ரெண்டு நாளா" -> {"en": "2 days", "ta": "2 நாட்களாக", "days": 2}. None if it can't be read."""
    if not raw:
        return None
    t = str(raw).lower()
    n = None
    m = re.search(r"\d+", t)
    if m:
        n = int(m.group())
    else:
        for w, v in _NUM.items():
            if w in t:
                n = v
                break
    if n is None:
        return None
    for key, unit, mult in _UNIT:
        if key in t:
            en = f"{n} {unit}{'' if n == 1 else 's'}"
            ta_unit = {"day": "நாட்களாக", "week": "வாரங்களாக", "month": "மாதங்களாக"}[unit]
            return {"en": en, "ta": f"{n} {ta_unit}", "days": n * mult}
    return None


def locality(slots: Dict[str, Any]) -> Optional[str]:
    j = str(slots.get("jurisdiction") or "")
    m = re.search(r"\(([^)]+)\)", j)
    return m.group(1) if m else None


def place_text(slots: Dict[str, Any]) -> str:
    loc = str(slots.get("location_address") or "").strip()
    area = locality(slots)
    if area and loc and area.lower() not in loc.lower():
        return f"{loc}, {area}"
    return loc or (area or "not given")


def submission(slots: Dict[str, Any]) -> Dict[str, Any]:
    """How the citizen (or, with their mandate, a delivery partner) files it. Public channels only (I1)."""
    ch = str(slots.get("fallback_channel") or "")
    if ch == "gcc_pgrs" or "Greater Chennai" in str(slots.get("jurisdiction") or ""):
        return {"channel_id": "gcc_pgrs", "how": "portal_or_helpline",
                "portal": "https://gccservices.in/pgr/registercomplaints", "helpline": "1913",
                "note_en": "GCC's complaint form opens without OTP. Copy the fields below, or call 1913.",
                "note_ta": "சென்னை மாநகராட்சி புகார் படிவம் OTP இல்லாமல் திறக்கும். கீழே உள்ள விவரங்களை நகலெடுக்கலாம், அல்லது 1913-க்கு அழைக்கலாம்."}
    return {"channel_id": "cm_helpline", "how": "helpline_or_email",
            "portal": "https://cmhelpline.tnega.org/portal/en/signin", "helpline": "1100", "email": "cmcell@tn.gov.in",
            "note_en": "Call the CM Helpline 1100, or file on its portal (mobile OTP).",
            "note_ta": "முதல்வர் உதவி எண் 1100-க்கு அழையுங்கள், அல்லது அதன் இணையதளத்தில் பதிவு செய்யுங்கள் (மொபைல் OTP)."}


def build_draft(slots: Dict[str, Any], case_id: Optional[str], revision: int, *, sealed: bool) -> Dict[str, Any]:
    cat = str(slots.get("category") or "")
    cat_en, cat_ta = CATEGORY.get(cat, (cat.replace("_", " ").capitalize() or "Civic problem", "குடிமை பிரச்சனை"))
    place = place_text(slots)
    dur = normalise_duration(slots.get("duration"))
    office = slots.get("target_agency") or "the concerned local body"
    ward = slots.get("ward")
    district = slots.get("district")
    words = slots.get("issue_description")
    sub = submission(slots)

    facts: List[Dict[str, str]] = []
    for key in ("category", "location_address", "duration", "ward", "district", "jurisdiction", "target_agency"):
        if key == "category" and cat:
            val = f"{cat_ta} ({cat_en})"
        elif key == "location_address":
            val = place if slots.get("location_address") else ""
        elif key == "duration":
            val = f"{dur['ta']} ({dur['en']})" if dur else (str(slots.get("duration")) if slots.get("duration") else "")
        else:
            val = str(slots.get(key) or "")
        if val:
            facts.append({"key": key, "label_en": SLOT_LABELS[key][0], "label_ta": SLOT_LABELS[key][1], "value": val})

    since_en = f" for {dur['en']}" if dur else ""
    since_ta = f" {dur['ta']}" if dur else ""
    where_en = place + (f" ({ward}" + (f", {district}" if district else "") + ")" if ward else (f" ({district})" if district else ""))
    subject_en = f"{cat_en} at {place}"
    subject_ta = f"{place} — {cat_ta}"
    body_en = (f"Sir/Madam,\n\nI wish to report: {cat_en.lower()} at {where_en}{since_en}. "
               f"I request {office} to inspect the place and fix the problem, and to share a complaint reference number.\n\n"
               f"Thank you.")
    body_ta = (f"ஐயா/அம்மா,\n\n{where_en} பகுதியில்{since_ta} {cat_ta}. "
               f"இதை ஆய்வு செய்து சரிசெய்யவும், புகார் எண்ணை தெரிவிக்கவும் தாழ்மையுடன் கேட்டுக்கொள்கிறேன்.\n\nநன்றி.")
    text = "\n".join([
        "GRIEVANCE PETITION / புகார் மனு" + ("" if sealed else "  [DRAFT, NOT CONFIRMED]"),
        f"Reference (ours, not an office number): {case_id or 'pending'} · revision {revision}",
        f"To / பெறுநர்: {office}",
        f"Subject: {subject_en}",
        f"பொருள்: {subject_ta}",
        "",
        body_ta,
        "",
        body_en,
        "",
        "Facts / விவரங்கள்:",
        *[f"- {f['label_en']} / {f['label_ta']}: {f['value']}" for f in facts],
        "",
        "Citizen's words as transcribed by speech-to-text (may contain errors) / பேச்சிலிருந்து எழுதிய குடிமகனின் வார்த்தைகள்:",
        str(words or "not recorded"),
        "",
        "Complainant: not collected on this call; the citizen files with their own details.",
        f"How to submit: {sub['note_en']}",
        "  " + " · ".join(x for x in (f"Portal: {sub['portal']}" if sub.get("portal") else "", f"Helpline: {sub['helpline']}" if sub.get("helpline") else "",
                                      f"Email: {sub['email']} (with your consent)" if sub.get("email") else "") if x),
        "Status: NOT SENT to any office. NammaKural prepared this draft only.",
    ])
    return {"case_id": case_id, "revision": revision, "sealed": sealed, "to": office, "subject_en": subject_en,
            "subject_ta": subject_ta, "body_en": body_en, "body_ta": body_ta, "facts": facts, "citizen_words": words,
            "submission": sub, "text": text}


def render_petition(slots: Dict[str, Any], case_id: str, revision: int) -> str:
    """Drop-in for build 5's generate_formal_petition (used when the case is sealed)."""
    return build_draft(slots, case_id, revision, sealed=True)["text"]
