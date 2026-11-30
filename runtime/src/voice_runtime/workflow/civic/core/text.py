"""Small text helpers shared by the civic core."""

from __future__ import annotations

import re

_PUNCT_RE = re.compile(r"[^\w\s\u0B80-\u0BFF]+", re.UNICODE)


def strip_punctuation(text: str) -> str:
    return _PUNCT_RE.sub("", text or "").strip().lower()
