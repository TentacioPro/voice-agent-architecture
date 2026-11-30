"""Conversation repair for the code-only civic flow (owner's first human call, 29 Nov).

The flow engine only knows complaint slots. On a real call the caller also asks what the agent can do,
says hello, checks the line ("கேக்குதா?") and answers the agent's own offers. Before this module every one of
those fell into the slot fallback, which said "couldn't hear clearly" (false: STT had them at confidence 1.0),
repeated one sentence four times, and offered a human that does not exist.

Rules, all decided in code (I2: no LLM decides civic state):
- meta intents (help, greeting, line check, human) are answered at every state, consent included, then the
  reply bridges back to what the flow needs next;
- the repair wording follows the cause: "couldn't hear" only for empty text or low STT confidence; otherwise say
  what was heard and ask again, escalating rephrase -> examples -> typing;
- no human handoff exists in this build, so the agent never offers one and says so plainly when asked;
- the same reply is never spoken twice in a row.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List, Optional

_PUNCT = re.compile(r"[\s\.,!?।'\"\-:;()]+")
_TAMIL = re.compile(r"[஀-௿]")

LOW_CONFIDENCE = 0.6

HELP_PATTERNS = [
    r"என்ன\s*(பண்ண|செய்ய)\s*முடியும்",
    r"என்ன\s*(பண்ணுவீங்க|செய்வீங்க|பண்ணுவீர்கள்|செய்வீர்கள்)",
    r"என்ன\s*உதவி",
    r"எப்படி\s*உதவ",
    r"(யார்|யாரு)\s*நீங்க|நீங்க\s*(யார்|யாரு)",
    r"வேற\s*(எதுவும்|ஏதாவது)\s*சொல்ல",
    r"\bwhat\s+(can|do)\s+you\s+do\b",
    r"\bwho\s+are\s+you\b",
    r"\bhow\s+(does\s+this|do\s+you)\s+work\b",
    r"\benna\s+(panna|seiya|seyya)\s+mudiyum\b",
    r"\benna\s+(pannuveenga|seiveenga)\b",
    r"^help( me)?$",
]
HEAR_PATTERNS = [
    r"கேக்குதா", r"கேட்குதா", r"கேக்குதுங்களா", r"கேட்கிறதா", r"கேக்குதுல்ல", r"இருக்கீங்களா",
    r"\bke+t?u?k+u+(th|dh|t|d)aa?\b",
    r"\bcan\s+you\s+hear\b", r"\bare\s+you\s+there\b", r"\birukk?eengala\b",
]
GREETING_WORDS = {"hello", "helo", "hallo", "hi", "hey", "ஹலோ", "ஹல்லோ", "ஹாய்", "வணக்கம்", "vanakkam", "vanakam"}
HUMAN_PATTERNS = [
    r"இணை(ங்க|ங்கள்|யுங்க|ச்சு|ச்சி|த்து|க்கணும்|க்கவும்)",
    r"மனித|மனுஷ|மனிதர்", r"அதிகாரி\s*(கிட்ட|யிடம்|இடம்)", r"ஆள்\s*கிட்ட",
    r"\bconnect\b", r"\bhuman\b", r"\boperator\b", r"\breal\s+person\b", r"\bofficer\b", r"\bagent\s+kitta\b",
]
YES_WORDS = {"ஆமா", "ஆமாம்", "ஆம்", "சரி", "சரிங்க", "ok", "okay", "yes", "aama", "aamam", "sari", "seri", "பண்ணுங்க"}
# words that carry no complaint content; what is left after removing them and the meta phrase decides whether
# the utterance was only a meta question or also a complaint
FILLERS = {
    "சரி", "சரிங்க", "இல்ல", "இல்லை", "ஆமா", "ஆமாம்", "ok", "okay", "so", "and", "then", "the", "you", "me",
    "உங்களால", "உங்களுக்கு", "நீங்க", "நீங்கள்", "நான்", "என்னால", "கேக்குறேன்", "கேட்கிறேன்", "பேசுறது",
    "பேசுறேன்", "அப்போ", "அப்ப", "சொல்லுங்க", "ங்க", "னு", "sir", "madam", "அம்மா", "அண்ணா", "please",
    "இதைத்", "இதை", "தவிர", "மாட்டீங்களா", "எனக்கு", "ஒரு",
}

HELP_TA = [
    "நான் நம்ம குரல், புகார் பதிவு உதவியாளர். தெரு விளக்கு, குடிநீர், சாலை பள்ளம், சாக்கடை, குப்பை மாதிரி பிரச்சனையும் "
    "இடமும் சொன்னா, ஒரு மனு வரைவு தயார் செய்வேன்; அதை நீங்க போர்டல் அல்லது 1913-ல் சமர்ப்பிக்கலாம்.",
    "சுருக்கமா: உங்க பகுதியில் உள்ள பிரச்சனையும் இடமும் சொல்லுங்க, நான் அதை ஒரு மனுவா எழுதித் தருவேன்.",
]
GREETING_TA = ["வணக்கம்! நல்லா கேக்குது.", "வணக்கம், கேக்குதுங்க."]
HEAR_TA = ["ஆமா, நல்லா கேக்குது.", "கேக்குதுங்க, தெளிவா கேக்குது."]
HUMAN_TA = [
    "இது சோதனை சேவை, இப்போது மனித உதவியாளர் யாரும் இல்லை. நீங்க இங்கேயே சொல்லலாம், இல்ல திரையில் தட்டச்சு செய்யலாம்.",
    "மன்னிக்கவும், இந்த சேவையில் மனித உதவியாளர் இணைப்பு இல்லை. திரையில் உள்ள பெட்டியில் பிரச்சனையை தட்டச்சு செய்யலாம்.",
]

CONSENT_BRIDGE_TA = [
    "தொடங்க, உங்கள் விவரங்களை குறித்துக்கொள்ளலாமா? ஆமா அல்லது வேண்டாம் சொல்லுங்க.",
    "விவரங்களை குறித்துக்கொள்ள சம்மதமா? ஆமா அல்லது வேண்டாம்.",
]
CONSENT_REASK_TA = [
    "ஆமா அல்லது வேண்டாம் என்று சொல்லுங்க, இல்ல திரையில் சம்மதம் பொத்தானை அழுத்துங்க.",
    "உங்கள் புகாரை பதிவு செய்ய சம்மதம்னா 'ஆமா' சொல்லுங்க; வேண்டாம்னா 'வேண்டாம்'.",
]

UNHEARD_TA = [
    "சரியா கேட்கல, இன்னொரு முறை சொல்லுங்க.",
    "குரல் சரியா வரல. மைக் பக்கத்துல கொஞ்சம் மெதுவா சொல்லுங்க.",
    "இன்னும் சரியா கேட்கல. திரையில் கீழே உள்ள பெட்டியில் தட்டச்சு செய்யலாம்.",
]
TYPE_TA = [
    "சொல்ல கஷ்டமா இருந்தா, திரையில் கீழே உள்ள பெட்டியில் தட்டச்சு செய்யலாம். இல்ல, பிரச்சனையும் இடமும் இங்கேயே சொல்லுங்க.",
    "திரையில் உள்ள பெட்டியில் ஒரு வரி தட்டச்சு செய்தாலும் போதும், உதாரணமா 'தெரு விளக்கு எரியல'.",
]
# per goal: what we failed to find, a rephrased question, and examples
GOAL_TA = {
    "category": ("பிரச்சனை", "எந்த பிரச்சனை, எங்கே? ஒரு வரியில சொல்லுங்க.",
                 "உதாரணமா இப்படி சொல்லலாம்: 'எங்க தெருவுல மூணு நாளா தெரு விளக்கு எரியல', இல்ல 'சாக்கடை அடைச்சிருக்கு'. உங்க பிரச்சனை என்ன?"),
    "location_address": ("இடம்", "இந்த பிரச்சனை எந்த பகுதியில, எந்த தெருவுல இருக்கு?",
                         "உதாரணமா: 'வேளச்சேரி, பஸ் ஸ்டாப் பக்கத்துல', இல்ல 'அண்ணா நகர், டவர் பார்க் பின்னாடி'. இடம் எங்கே?"),
    "issue_description": ("விவரம்", "அங்க என்ன நடக்குது, எவ்வளவு நாளா? ஒரு வரியில சொல்லுங்க.",
                          "உதாரணமா: 'ரெண்டு நாளா தண்ணீர் வரல', இல்ல 'பள்ளத்துல தண்ணி தேங்கி நிக்குது'. என்ன நடக்குது?"),
}
CONFIRM_REPAIR_TA = [
    "சரியா இருந்தா 'உறுதி' சொல்லுங்க; மாற்றணும்னா என்ன மாற்றணும்னு சொல்லுங்க.",
    "திரையில் உள்ள உறுதி பொத்தானையும் அழுத்தலாம், இல்ல 'confirm' என்று சொல்லுங்க.",
]
STILL_LISTENING_TA = ["சொல்லுங்க, கேட்டுக்கிட்டு இருக்கேன்.", "நான் இங்கே இருக்கேன், சொல்லுங்க."]


def norm(text: str) -> str:
    return _PUNCT.sub(" ", unicodedata.normalize("NFC", text or "").lower()).strip()


def _any(patterns: Iterable[str], text: str) -> Optional[re.Match]:
    for p in patterns:
        m = re.search(p, text)
        if m:
            return m
    return None


def _residual(text: str, pattern_hit: Optional[re.Match]) -> List[str]:
    t = text
    if pattern_hit:
        t = t[: pattern_hit.start()] + " " + t[pattern_hit.end():]
    out = []
    for tok in t.split():
        if tok in FILLERS or tok in GREETING_WORDS or tok in YES_WORDS:
            continue
        if any(tok.startswith(s) for s in ("முடியும்", "கேக்குறேன்", "கேட்கிறேன்")) or len(tok) <= 2:
            continue
        out.append(tok)
    return out


def has_complaint_content(text: str, category_aliases: Iterable[str]) -> bool:
    t = norm(text)
    padded = f" {t} "
    for a in category_aliases:
        a = norm(a)
        if not a:
            continue
        if (_TAMIL.search(a) and a in t) or f" {a} " in padded:
            return True
    return False


def classify_meta(text: str, category_aliases: Iterable[str] = (), offered_human: bool = False) -> Optional[str]:
    """'help' | 'greeting' | 'hear_check' | 'human' | None. None means: hand the text to the flow."""
    t = norm(text)
    if not t:
        return None
    aliases = list(category_aliases)
    if has_complaint_content(t, aliases):
        return None  # "hello, தெரு விளக்கு எரியல" is a complaint first
    toks = t.split()
    if offered_human and len(toks) <= 3 and (set(toks) & YES_WORDS):
        return "human"
    m = _any(HUMAN_PATTERNS, t)
    if m:
        return "human"
    m = _any(HELP_PATTERNS, t)
    if m and len(_residual(t, m)) <= 3:
        return "help"
    m = _any(HEAR_PATTERNS, t)
    if m and len(_residual(t, m)) <= 3:
        return "hear_check"
    if toks and toks[0] in GREETING_WORDS and len(_residual(t, None)) == 0:
        return "greeting"
    return None


def meta_reply(kind: str, n: int) -> str:
    pool = {"help": HELP_TA, "greeting": GREETING_TA, "hear_check": HEAR_TA, "human": HUMAN_TA}[kind]
    return pool[n % len(pool)]


def repair_cause(text: str, confidence: Optional[float]) -> str:
    """'unheard' only when there is nothing usable or STT itself was unsure; typed text is never 'unheard'."""
    if not norm(text):
        return "unheard"
    if confidence is not None and confidence < LOW_CONFIDENCE:
        return "unheard"
    return "not_understood"


def echo(text: str, limit: int = 40) -> Optional[str]:
    """What we heard, for saying back. Only Tamil script is echoed (Latin typed words would read badly in TTS)."""
    t = " ".join((text or "").split())
    if not t or not _TAMIL.search(t):
        return None
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + "…"


def repair_reply(goal: Optional[str], level: int, cause: str, heard: str, base_prompt: str) -> str:
    """level counts consecutive no-progress turns (1 = first)."""
    if cause == "unheard":
        return UNHEARD_TA[min(level, len(UNHEARD_TA)) - 1]
    if goal == "confirm_draft":
        return base_prompt if level == 1 else CONFIRM_REPAIR_TA[(level - 2) % len(CONFIRM_REPAIR_TA)]
    label, rephrase, examples = GOAL_TA.get(goal or "", ("விவரம்", base_prompt, base_prompt))
    if level == 1:
        e = echo(heard)
        said = f"'{e}' என்று கேட்டேன், ஆனா அதுல {label} புரியல." if e else f"கேட்டேன், ஆனா அதுல {label} புரியல."
        return f"{said} {rephrase}"
    if level == 2:
        return examples
    return TYPE_TA[((level - 3) // 2) % len(TYPE_TA)] if level % 2 == 1 else examples


def same_reply(a: Optional[str], b: Optional[str]) -> bool:
    return bool(a) and bool(b) and norm(a) == norm(b)
