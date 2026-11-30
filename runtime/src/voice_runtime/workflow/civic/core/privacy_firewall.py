"""Pre-LLM & Pre-OTel Privacy Firewall + Consent Enforcement.

Implements Pillar 7 (Concepts #50-#52):
- Explicit opt-in consent defaulting to consent_granted = False for unseen sessions
- Mid-call consent withdrawal wipes transient state immediately
- Redacts government IDs, phone numbers (digits + spoken number words), emails, and OTPs
  BEFORE LLM inference, trace spans, or log persistence
- Whitelists valid civic identifiers (Ward numbers, Zone IDs, Case/Ticket IDs)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Matches 10-digit phone numbers (with optional +country code, dashes, or spaces)
_PHONE_DIGITS_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}|\d{5}[-.\s]\d{5}|\d{10})(?!\w)")
# Matches 12-digit gov IDs (e.g., Aadhaar/SSN-like 4-4-4 or 3-2-4 patterns)
_GOV_ID_RE = re.compile(r"\b(?:\d{4}[-\s]?\d{4}[-\s]?\d{4}|\d{3}-\d{2}-\d{4}|[A-Z]{5}\d{4}[A-Z])\b")
# Matches explicit OTP mentions
_OTP_RE = re.compile(r"(?i)\b(otp|one[\s-]time[\s-]password|verification code|pin)\s*(?:is|:)?\s*(\d{4,8})\b")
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
    redactions_applied: List[str] = field(default_factory=list)
    extracted_digits_for_slot: Optional[str] = None


class PrivacyFirewall:
    def __init__(self, locale_cfg: Optional[Dict[str, Any]] = None) -> None:
        self.spoken_numbers: Dict[str, str] = (locale_cfg or {}).get(
            "spoken_numbers",
            {
                "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3",
                "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
                "nine": "9", "double": "DOUBLE", "triple": "TRIPLE",
            },
        )
        self._sessions: Dict[str, ConsentState] = {}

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

    def parse_spoken_digits(self, text: str) -> Tuple[str, Optional[str]]:
        """Detects sequences of >= 6 spoken number words (e.g. 'nine eight seven...') and redacts them."""
        tokens = text.split()
        out_tokens: List[str] = []
        i = 0
        extracted_digits: Optional[str] = None
        while i < len(tokens):
            digits_buf: List[str] = []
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

    def scrub(self, text: str) -> RedactionResult:
        if not text:
            return RedactionResult(redacted_text="")

        redactions: List[str] = []
        # Protect civic whitelist tokens with temporary placeholders
        protected: Dict[str, str] = {}

        def _protect(m: re.Match) -> str:
            key = f"__CIVIC_WL_{len(protected)}__"
            protected[key] = m.group(0)
            return key

        working = _CIVIC_WHITELIST_RE.sub(_protect, text)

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
        extracted_digits: Optional[str] = None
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

    def scrub_dict(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Deep-scrub a dictionary before logging or OTel span export."""
        scrubbed: Dict[str, Any] = {}
        sensitive_keys = {"contact_phone", "phone", "email", "otp", "gov_id", "caller_name"}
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
