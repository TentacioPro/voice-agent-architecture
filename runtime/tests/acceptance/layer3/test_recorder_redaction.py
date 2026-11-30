"""The call recorder's trace scrub uses the locale's number words.

Bug caught: `voice/recorder.py` built its firewall with no locale, so it knew only English digit words
and a spoken Tamil or Tanglish Aadhaar number went into the trace unredacted.
"""

from __future__ import annotations

import pytest

from voice_runtime.voice import recorder

from .test_aadhaar_redaction import AADHAAR, EN, TA, TANG, spoken

pytestmark = pytest.mark.layer3


@pytest.mark.parametrize("words", [EN, TA, TANG], ids=["en", "ta", "tanglish"])
def test_spoken_aadhaar_is_redacted_in_traces(words):
    said = spoken(words)
    out = recorder.scrub(f"aadhaar number {said}, ration kadaila arisi tharala")
    assert said not in out
    assert AADHAAR not in out
    assert "[REDACTED_AADHAAR]" in out


def test_digit_aadhaar_is_redacted_in_trace_objects():
    out = recorder._scrub_obj({"user_text": f"ஆதார் எண் {AADHAAR}", "nested": [f"no keyword {AADHAAR}"]})
    assert AADHAAR not in str(out)
