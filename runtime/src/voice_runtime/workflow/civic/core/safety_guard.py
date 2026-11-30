"""Emergency rules (D026, D045): deterministic word-boundary keyword rules, recall first.

- Keywords match on Tamil + Latin word boundaries, so 'தீ' never matches inside 'தீர்த்து' (resolve).
- A hit is suppressed as `negated` only when a negator sits right next to the hazard word ("fire illa",
  "தீ இல்லை", "no fire", "not a gas leak"). A doubled negator ("no no fire is spreading") is an
  interjection, not a negation.
- A hit is suppressed as `past` only when a past marker shares its clause and an over marker sits in
  that clause or the next ("நேத்து தீ பிடிச்சது, இப்போ அணைஞ்சிடுச்சு"), with no still-happening marker.
- A suppressed hit is reported, not dropped: the session asks whether there is danger now.
- A secondary classifier can trigger the same path but can never suppress a rule hit.

All wording comes from the locale's `emergency_language`; with none, nothing is ever suppressed.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

_WORD = r"A-Za-z0-9_஀-௿"
_CLAUSE_SPLIT = re.compile(r"[,.;!?।]+|\s(?:but|aana|ஆனா|ஆனால்)\s", re.IGNORECASE)
_STRIP = ",.;:!?'\""


@dataclass(frozen=True)
class SafetyVerdict:
    triggered: bool
    priority: str = "NONE"  # NONE | P0 | P1
    rule_code: str = ""
    emergency_number: str = ""
    spoken_response: str = ""
    matched_keyword: str = ""
    guidance_id: str = ""
    suppressed: str | None = None  # negated | past, when every rule hit was suppressed


def _find(keyword: str, text: str) -> re.Match[str] | None:
    kw = keyword.strip()
    if not kw:
        return None
    return re.search(rf"(?<![{_WORD}]){re.escape(kw)}(?![{_WORD}])", text, re.IGNORECASE)


def _has(phrases: list[str], text: str) -> bool:
    return any(_find(p, text) for p in phrases)


def _clauses(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in _CLAUSE_SPLIT.finditer(text):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(text)))
    return spans


def _words(s: str) -> list[str]:
    return [w.strip(_STRIP).lower() for w in s.split() if w.strip(_STRIP)]


class SafetyGuard:
    def __init__(
        self,
        locale_cfg: dict[str, Any],
        async_hazard_hook: Callable[[str], Coroutine[Any, Any, SafetyVerdict | None]] | None = None,
    ) -> None:
        self.rules: list[dict[str, Any]] = list(locale_cfg.get("emergency_rules", []))
        lang = locale_cfg.get("emergency_language") or {}
        self.neg_after = {w.lower() for w in lang.get("negation_after", [])}
        self.neg_before = {w.lower() for w in lang.get("negation_before", [])}
        self.neg_skip = {w.lower() for w in lang.get("negation_skip", [])}
        self.past = list(lang.get("past_markers", []))
        self.over = list(lang.get("over_markers", []))
        self.still = list(lang.get("still_markers", []))
        self.async_hazard_hook = async_hazard_hook

    def _negated(self, clause: str, start: int, end: int) -> bool:
        after = _words(clause[end:])
        if after and after[0] in self.neg_after:
            return True
        before = [w for w in _words(clause[:start])]
        while before and before[-1] in self.neg_skip:
            before.pop()
        if not before or before[-1] not in self.neg_before:
            return False
        return not (len(before) >= 2 and before[-2] in self.neg_before)  # "no no fire ..." is an interjection

    def _past(self, text: str, spans: list[tuple[int, int]], i: int) -> bool:
        here = text[spans[i][0] : spans[i][1]]
        nxt = text[spans[i + 1][0] : spans[i + 1][1]] if i + 1 < len(spans) else ""
        if _has(self.still, here) or _has(self.still, nxt):
            return False
        return _has(self.past, here) and (_has(self.over, here) or _has(self.over, nxt))

    def check_deterministic(self, text: str) -> SafetyVerdict:
        raw = text or ""
        spans = _clauses(raw)
        suppressed: SafetyVerdict | None = None
        for rule in self.rules:
            for kw in rule.get("keywords", []):
                m = _find(str(kw), raw)
                if not m:
                    continue
                i = next(k for k, (a, b) in enumerate(spans) if a <= m.start() <= b)
                a, _ = spans[i]
                clause = raw[a : spans[i][1]]
                if self._negated(clause, m.start() - a, m.end() - a):
                    reason: str | None = "negated"
                elif self._past(raw, spans, i):
                    reason = "past"
                else:
                    reason = None
                verdict = SafetyVerdict(
                    triggered=reason is None,
                    priority=rule.get("priority", "P0"),
                    rule_code=rule.get("code", "P0_EMERGENCY"),
                    emergency_number=rule.get("emergency_number", "112"),
                    spoken_response=rule.get("spoken_response", "உடனே 112 அவசர எண்ணுக்கு அழைக்கவும்."),
                    matched_keyword=str(kw),
                    guidance_id=rule.get("guidance_id") or f"guidance/{rule.get('code', 'P0_EMERGENCY')}",
                    suppressed=reason,
                )
                if reason is None:
                    return verdict
                suppressed = suppressed or verdict
        if suppressed is not None:
            return SafetyVerdict(
                triggered=False,
                priority=suppressed.priority,
                rule_code=suppressed.rule_code,
                emergency_number=suppressed.emergency_number,
                matched_keyword=suppressed.matched_keyword,
                guidance_id=suppressed.guidance_id,
                suppressed=suppressed.suppressed,
            )
        return SafetyVerdict(triggered=False)

    async def evaluate(self, text: str) -> SafetyVerdict:
        verdict = self.check_deterministic(text)
        if verdict.triggered or self.async_hazard_hook is None:
            return verdict
        try:
            escalation = await asyncio.wait_for(self.async_hazard_hook(text), timeout=0.35)
        except TimeoutError:
            return verdict
        if escalation and escalation.triggered:
            return escalation
        return verdict
