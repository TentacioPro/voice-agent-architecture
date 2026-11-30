"""Provider-Independent Speech Normalizer & Selective Pacing.

Implements Pillar 6 (Concepts #45-#49):
- Strict display_text vs. tts_text split
- Strips markdown, emojis, URLs, and code fences
- Expands acronyms and applies versioned pronunciation overrides
- First-chunk streaming clause splitter (flushes first 3-5 word clause immediately)
- Selective 0.75x speaking rate with grouped digit pauses strictly for critical readbacks
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from voice_runtime.workflow.civic.core.contracts import SpokenPlan

_MARKDOWN_RE = re.compile(r"[*_`~#>]+")
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002600-\U000027BF"
    "\U0001FA00-\U0001FAFF"
    "]+",
    flags=re.UNICODE,
)
_URL_RE = re.compile(r"https?://\S+")
_LONG_DIGITS_RE = re.compile(r"\b(\d{6,12})\b")
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.!?,;:])\s+")


class SpeechNormalizer:
    def __init__(
        self,
        locale_cfg: Dict[str, Any],
        vocab_pack: Dict[str, Any],
        first_chunk_words: int = 4,
        critical_readback_rate: float = 0.75,
    ) -> None:
        self.acronyms: Dict[str, str] = dict(locale_cfg.get("acronyms", {}))
        self.pronunciations: Dict[str, str] = dict(vocab_pack.get("tts_pronunciations", {}))
        self.first_chunk_words = max(3, min(first_chunk_words, 6))
        self.critical_readback_rate = critical_readback_rate

    def update_vocab_pack(self, vocab_pack: Dict[str, Any]) -> None:
        self.pronunciations = dict(vocab_pack.get("tts_pronunciations", {}))

    def _group_digits(self, m: re.Match) -> str:
        digits = m.group(1)
        # Group into 3-3-4 or pairs with comma pauses for natural readback
        if len(digits) == 10:
            return f"{digits[:5]}, {digits[5:]}"
        return ", ".join(" ".join(digits[i : i + 3]) for i in range(0, len(digits), 3))

    def normalize(self, display_text: str, is_critical_readback: bool = False) -> SpokenPlan:
        text = display_text or ""
        text = _URL_RE.sub("the link on your screen", text)
        text = _MARKDOWN_RE.sub("", text)
        text = _EMOJI_RE.sub("", text)
        text = re.sub(r"\s+", " ", text).strip()

        applied: List[str] = []

        # Versioned pronunciation overrides
        for term, spoken in self.pronunciations.items():
            if term in text:
                text = text.replace(term, spoken)
                applied.append(f"{term}->{spoken}")

        # Acronym expansion
        for acr, expanded in self.acronyms.items():
            pattern = re.compile(rf"\b{re.escape(acr)}\b")
            if pattern.search(text):
                text = pattern.sub(expanded, text)
                applied.append(f"{acr}->{expanded}")

        # Group long digit strings (phone numbers / reference IDs) for clarity
        if is_critical_readback or _LONG_DIGITS_RE.search(text):
            text = _LONG_DIGITS_RE.sub(self._group_digits, text)

        # First-chunk streaming split: flush first 3-5 words immediately for low TTFB
        chunks = self._split_for_streaming(text)
        rate = self.critical_readback_rate if is_critical_readback else 1.0
        return SpokenPlan(
            chunks=tuple(chunks),
            speaking_rate=rate,
            pronunciation_applied=tuple(applied),
        )

    def _split_for_streaming(self, text: str) -> List[str]:
        if not text:
            return []
        clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(text) if c.strip()]
        if not clauses:
            return [text]

        first = clauses[0]
        words = first.split()
        result: List[str] = []
        if len(words) > self.first_chunk_words + 2:
            result.append(" ".join(words[: self.first_chunk_words]))
            result.append(" ".join(words[self.first_chunk_words :]))
        else:
            result.append(first)
        result.extend(clauses[1:])
        return result
