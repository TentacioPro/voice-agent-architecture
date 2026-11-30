"""Global Safety Interrupts: Word/Morpheme-Boundary-Safe P0/P1 Emergency Guard.

Fixes the critical Tamil substring false-alarm bug:
- Never matches bare substrings like 'தீ' inside 'தீர்த்து' ('resolve')!
- Uses Unicode-aware Tamil + Latin word-boundary regexes so only genuine hazard
  terms trigger P0/P1 emergency routing (e.g., 1912 TANGEDCO + 108/112 medical).
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any, Callable, Coroutine, Dict, List, Optional


@dataclass(frozen=True)
class SafetyVerdict:
    triggered: bool
    priority: str = "NONE"  # NONE | P0 | P1
    rule_code: str = ""
    emergency_number: str = ""
    spoken_response: str = ""
    matched_keyword: str = ""


def _boundary_match(keyword: str, text: str) -> bool:
    """Matches keyword strictly on Tamil + Latin word boundaries (prevents 'தீ' matching 'தீர்த்து')."""
    kw = keyword.strip()
    if not kw:
        return False
    # Tamil Unicode block is \u0B80-\u0BFF; treat Latin letters/digits + Tamil chars as word characters
    pattern = rf"(?<![A-Za-z0-9_\u0B80-\u0BFF]){re.escape(kw)}(?![A-Za-z0-9_\u0B80-\u0BFF])"
    return re.search(pattern, text, re.IGNORECASE) is not None


class SafetyGuard:
    def __init__(
        self,
        locale_cfg: Dict[str, Any],
        async_hazard_hook: Optional[Callable[[str], Coroutine[Any, Any, Optional[SafetyVerdict]]]] = None,
    ) -> None:
        self.rules: List[Dict[str, Any]] = list(locale_cfg.get("emergency_rules", []))
        self.async_hazard_hook = async_hazard_hook

    def check_deterministic(self, text: str) -> SafetyVerdict:
        raw = text or ""
        for rule in self.rules:
            for kw in rule.get("keywords", []):
                if _boundary_match(str(kw), raw):
                    return SafetyVerdict(
                        triggered=True,
                        priority=rule.get("priority", "P0"),
                        rule_code=rule.get("code", "P0_EMERGENCY"),
                        emergency_number=rule.get("emergency_number", "112"),
                        spoken_response=rule.get(
                            "spoken_response",
                            "இது உயிர் ஆபத்து அவசர நிலை! உடனே 112 அவசர எண்ணுக்கு அழைக்கவும்.",
                        ),
                        matched_keyword=str(kw),
                    )
        return SafetyVerdict(triggered=False)

    async def evaluate(self, text: str) -> SafetyVerdict:
        verdict = self.check_deterministic(text)
        if verdict.triggered:
            return verdict
        if self.async_hazard_hook is not None:
            try:
                async_verdict = await asyncio.wait_for(self.async_hazard_hook(text), timeout=0.35)
                if async_verdict and async_verdict.triggered:
                    return async_verdict
            except asyncio.TimeoutError:
                pass
        return verdict
