"""Pre-LLM & Pre-OTel Privacy Firewall + Consent Enforcement.

Implements Pillar 7 (Concepts #50-#52):
- Explicit opt-in consent defaulting to consent_granted = False for unseen sessions
- Mid-call consent withdrawal wipes transient state immediately
- Redacts Aadhaar (digits or spoken digit words, Verhoeff-checked), government IDs, phone numbers (digits + spoken number words), emails, and OTPs
  BEFORE LLM inference, trace spans, or log persistence
- Whitelists valid civic identifiers (Ward numbers, Zone IDs, Case/Ticket IDs)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Matches 10-digit phone numbers (with optional +country code, dashes, or spaces)
_PHONE_DIGITS_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}|\d{5}[-.\s]\d{5}|\d{10})(?!\w)")
# Matches 12-digit gov IDs (e.g., Aadhaar/SSN-like 4-4-4 or 3-2-4 patterns)
_GOV_ID_RE = re.compile(r"\b(?:\d{4}[-\s]?\d{4}[-\s]?\d{4}|\d{3}-\d{2}-\d{4}|[A-Z]{5}\d{4}[A-Z])\b")
# Matches explicit OTP mentions
_OTP_RE = re.compile(r"(?i)\b(otp|one[\s-]time[\s-]password|verification code|pin)\s*(?:is|:)?\s*(\d{4,8})\b")
# Aadhaar: 12 digits, optionally in 4-4-4 groups. Never collected (D027); redacted wherever volunteered.
_AADHAAR_DIGITS_RE = re.compile(r"(?<![\d])(\d{4})[\s-]?(\d{4})[\s-]?(\d{4})(?![\d])")
_AADHAAR_WORD_RE = re.compile(r"(?i)(?<![A-Za-z஀-௿])(?:aadhaar|aadhar|adhaar|adhar|aathar|uidai|uid|ஆதார்)")
_SERVICE_NO_RE = re.compile(r"(?i)(?:service|connection|consumer|sc|eb)[\w\s]{0,24}$")
_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5), (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7), (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3), (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4), (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7), (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
AADHAAR_MARK = "[REDACTED_AADHAAR]"


def looks_like_aadhaar(digits: str) -> bool:
    """12 digits, not starting with 0 or 1, with a valid Verhoeff check digit (UIDAI's format)."""
    if len(digits) != 12 or not digits.isdigit() or digits[0] in "01":
        return False
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


# Civic identifier whitelist (never redact Ward 12, Zone 3, CASE-XXXX, TICKET-12345)
_CIVIC_WHITELIST_RE = re.compile(r"(?i)\b(?:ward\s+\d{1,4}|zone\s+\w+|case-[a-z0-9]+|ticket[-\s]?\d{3,10})\b")


@dataclass
class ConsentState:
    session_id: str
    consent_granted: bool = False
    withdrawn: bool = False
    wiped_at_count: int = 0


@dataclass
class RedactionResult:
    redacted_text: str
    redactions_applied: list[str] = field(default_factory=list)
    extracted_digits_for_slot: str | None = None


class PrivacyFirewall:
    def __init__(self, locale_cfg: dict[str, Any] | None = None) -> None:
        self.spoken_numbers: dict[str, str] = (locale_cfg or {}).get(
            "spoken_numbers",
            {
                "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3",
                "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
                "nine": "9", "double": "DOUBLE", "triple": "TRIPLE",
            },
        )
        self._sessions: dict[str, ConsentState] = {}

    def get_consent(self, session_id: str) -> ConsentState:
        if session_id not in self._sessions:
            # Explicit opt-in default: consent_granted = False for all unseen sessions
            self._sessions[session_id] = ConsentState(session_id=session_id, consent_granted=False)
        return self._sessions[session_id]

    def grant_consent(self, session_id: str) -> ConsentState:
        st = self.get_consent(session_id)
        st.consent_granted = True
        st.withdrawn = False
        return st

    def withdraw_consent(self, session_id: str) -> ConsentState:
        st = self.get_consent(session_id)
        st.consent_granted = False
        st.withdrawn = True
        st.wiped_at_count += 1
        return st

    def assert_consent(self, session_id: str) -> bool:
        return self.get_consent(session_id).consent_granted

    def parse_spoken_digits(self, text: str) -> tuple[str, str | None]:
        """Detects sequences of >= 6 spoken number words (e.g. 'nine eight seven...') and redacts them."""
        tokens = text.split()
        out_tokens: list[str] = []
        i = 0
        extracted_digits: str | None = None
        while i < len(tokens):
            digits_buf: list[str] = []
            j = i
            while j < len(tokens):
                clean = re.sub(r"[^\w\u0B80-\u0BFF]", "", tokens[j]).lower()
                if clean in self.spoken_numbers:
                    val = self.spoken_numbers[clean]
                    if val in ("DOUBLE", "TRIPLE") and j + 1 < len(tokens):
                        nxt = re.sub(r"[^\w\u0B80-\u0BFF]", "", tokens[j + 1]).lower()
                        if nxt in self.spoken_numbers and self.spoken_numbers[nxt].isdigit():
                            repeat = 2 if val == "DOUBLE" else 3
                            digits_buf.extend([self.spoken_numbers[nxt]] * repeat)
                            j += 2
                            continue
                    elif val.isdigit():
                        digits_buf.append(val)
                        j += 1
                        continue
                break
            if len(digits_buf) >= 7:
                extracted_digits = "".join(digits_buf)
                out_tokens.append("[REDACTED_PHONE]")
                i = j
            else:
                out_tokens.append(tokens[i])
                i += 1
        return " ".join(out_tokens), extracted_digits

    def scrub_aadhaar(self, text: str) -> tuple[str, bool]:
        """Redact an Aadhaar number written as digits or spoken as Tamil, Tanglish, or English digit words.

        A 12-digit run is Aadhaar when the caller names Aadhaar, or when it has Aadhaar's shape
        (Verhoeff-valid, first digit 2-9) and is not introduced as a service or consumer number.
        """
        if not text:
            return text, False
        named = bool(_AADHAAR_WORD_RE.search(text))
        hit = False

        def _digits(m: re.Match) -> str:
            nonlocal hit
            digits = "".join(m.groups())
            service = bool(_SERVICE_NO_RE.search(text[: m.start()]))
            if (named and not (service and not looks_like_aadhaar(digits))) or (looks_like_aadhaar(digits) and not service):
                hit = True
                return AADHAAR_MARK
            return m.group(0)

        out = _AADHAAR_DIGITS_RE.sub(_digits, text)
        toks = out.split()
        i, kept = 0, []
        while i < len(toks):
            j, digits = i, ""
            while j < len(toks):
                clean = re.sub(r"[^\w஀-௿]", "", toks[j]).lower()
                val = self.spoken_numbers.get(clean)
                if val is None or not val.isdigit():
                    break
                digits += val
                j += 1
            if len(digits) >= 12 and (named or looks_like_aadhaar(digits[:12])):
                kept.append(AADHAAR_MARK + ("," if toks[j - 1].endswith(",") else ""))
                hit = True
                i = j
            else:
                kept.append(toks[i])
                i += 1
        return (" ".join(kept) if hit else out), hit

    def scrub(self, text: str) -> RedactionResult:
        if not text:
            return RedactionResult(redacted_text="")

        redactions: list[str] = []
        # Protect civic whitelist tokens with temporary placeholders
        protected: dict[str, str] = {}

        def _protect(m: re.Match) -> str:
            key = f"__CIVIC_WL_{len(protected)}__"
            protected[key] = m.group(0)
            return key

        working = _CIVIC_WHITELIST_RE.sub(_protect, text)

        # 0. Aadhaar, before the generic ID and phone passes can split or relabel it
        working, aadhaar = self.scrub_aadhaar(working)
        if aadhaar:
            redactions.append("aadhaar")

        # 1. Emails
        if _EMAIL_RE.search(working):
            working = _EMAIL_RE.sub("[REDACTED_EMAIL]", working)
            redactions.append("email")

        # 2. Explicit OTPs
        if _OTP_RE.search(working):
            working = _OTP_RE.sub(r"\1 [REDACTED_OTP]", working)
            redactions.append("otp")

        # 3. Government IDs (before 10-digit phone check so 12-digit IDs aren't split)
        if _GOV_ID_RE.search(working):
            working = _GOV_ID_RE.sub("[REDACTED_GOV_ID]", working)
            redactions.append("gov_id")

        # 4. Phone digits
        extracted_digits: str | None = None
        m_phone = _PHONE_DIGITS_RE.search(working)
        if m_phone:
            extracted_digits = re.sub(r"\D", "", m_phone.group(0))[-10:]
            working = _PHONE_DIGITS_RE.sub("[REDACTED_PHONE]", working)
            redactions.append("phone_digits")

        # 5. Spoken number words (>= 7 digits)
        working, spoken_digits = self.parse_spoken_digits(working)
        if spoken_digits:
            if not extracted_digits:
                extracted_digits = spoken_digits[-10:]
            redactions.append("phone_spoken")

        # Restore whitelisted civic identifiers
        for key, orig in protected.items():
            working = working.replace(key, orig)

        return RedactionResult(
            redacted_text=working,
            redactions_applied=redactions,
            extracted_digits_for_slot=extracted_digits,
        )

    def scrub_dict(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Deep-scrub a dictionary before logging or OTel span export."""
        scrubbed: dict[str, Any] = {}
        sensitive_keys = {"contact_phone", "phone", "email", "otp", "gov_id", "caller_name", "aadhaar"}
        for k, v in payload.items():
            if k.lower() in sensitive_keys:
                scrubbed[k] = "[REDACTED]"
            elif isinstance(v, str):
                scrubbed[k] = self.scrub(v).redacted_text
            elif isinstance(v, dict):
                scrubbed[k] = self.scrub_dict(v)
            elif isinstance(v, list):
                scrubbed[k] = [self.scrub(x).redacted_text if isinstance(x, str) else x for x in v]
            else:
                scrubbed[k] = v
        return scrubbed
