"""Agent two: helpline guide.

Architecture `rag_llm`, deliberately unlike agent one: an LLM writes every reply, grounded by
retrieval that code runs before each reply, and an output check in code drops any sentence that
speaks a phone number the retrieved entries don't contain. No flow graph, no slots, no case.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from pathlib import Path
from typing import Any, AsyncIterable, Callable, Dict, List, Optional

from livekit.agents import Agent, llm
from livekit.agents.voice import ModelSettings

log = logging.getLogger("helpline-agent")

KB_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "helplines.json"
_WORD = re.compile(r"[\w஀-௿]+", re.UNICODE)
_DIGITS = re.compile(r"\d[\d\s-]{1,14}\d|\d")
_SENT_END = re.compile(r"([.!?।]\s)")


def _tokens(text: str) -> List[str]:
    return _WORD.findall(unicodedata.normalize("NFC", text or "").lower())


class HelplineKB:
    def __init__(self, path: Path = KB_PATH) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        self.meta = {k: v for k, v in data.items() if k != "entries"}
        self.entries: List[Dict[str, Any]] = data["entries"]

    def search(self, query: str, k: int = 2) -> List[Dict[str, Any]]:
        q = _tokens(query)
        qs = " ".join(q)
        scored = []
        for e in self.entries:
            score = 0.0
            for kw in e["keywords"]:
                kwl = kw.lower()
                if " " in kwl:
                    score += 2.0 if kwl in qs else 0.0
                elif kwl in q:
                    score += 2.0
                elif any(t.startswith(kwl) or kwl.startswith(t) for t in q if len(t) >= 4 and len(kwl) >= 4):
                    score += 1.0  # agglutinative Tamil / Tanglish suffixes ("thanniyum", "kuppaiyaa")
            if e["number"] in q:
                score += 3.0
            if score > 0:
                scored.append((score, e))
        scored.sort(key=lambda x: -x[0])
        return [e for _, e in scored[:k]]

    def allowed_numbers(self, entries: List[Dict[str, Any]]) -> set[str]:
        return {e["number"] for e in entries} | {"112"}


def numbers_in(text: str) -> set[str]:
    return {re.sub(r"\D", "", m) for m in _DIGITS.findall(text) if re.sub(r"\D", "", m)}


def check_sentence(sentence: str, allowed: set[str]) -> tuple[bool, set[str]]:
    """A sentence may only speak numbers from the retrieved entries (plus 112)."""
    bad = {n for n in numbers_in(sentence) if len(n) >= 3 and n not in allowed}
    return (not bad, bad)


SYSTEM = """You are a Tamil Nadu helpline guide on a phone call. Callers speak Tamil, Tanglish or English.
Reply in the caller's language, in at most two short spoken sentences, no lists, no markdown.
Use ONLY the helpline entries given in the latest system note. Say the number digit by digit.
If no entry fits, say you don't have a verified number and suggest the CM helpline 1100.
Never invent a number, a website or an office. You cannot file complaints; you only tell people where to call."""


class HelplineAgent(Agent):
    def __init__(
        self,
        *,
        call_id: str,
        config: Dict[str, Any],
        kb: Optional[HelplineKB] = None,
        on_decision: Optional[Callable[[Dict[str, Any]], None]] = None,
        llm_impl: Optional[llm.LLM] = None,
    ) -> None:
        super().__init__(instructions=config.get("system_prompt") or SYSTEM, llm=llm_impl)
        self.call_id = call_id
        self.cfg = config
        self.kb = kb or HelplineKB()
        self.on_decision = on_decision or (lambda d: None)
        self._allowed: set[str] = {"112", "1100"}
        self._retrieved: List[str] = []

    async def on_enter(self) -> None:
        self.session.say(self.cfg.get("greeting", "Vanakkam! Endha problem-ku endha helpline-nu sollren. Enna problem?"))

    def retrieve(self, query: str) -> str:
        """RAG step in code: retrieve for this turn and return the grounding note."""
        hits = self.kb.search(query, k=int(self.cfg.get("top_k", 2)))
        self._allowed = self.kb.allowed_numbers(hits) | {"1100"}
        self._retrieved = [h["id"] for h in hits]
        return "Helpline entries for this turn (only source of truth):\n" + (
            "\n".join(f"- {h['name']}: call {h['number']}. Covers: {h['covers']}." for h in hits)
            if hits else "- none matched; offer CM helpline 1100"
        )

    async def llm_node(
        self, chat_ctx: llm.ChatContext, tools: list, model_settings: ModelSettings
    ) -> AsyncIterable[str]:
        """Stream the model's reply sentence by sentence; drop sentences with unverified numbers."""
        query = ""
        for item in reversed(chat_ctx.items):
            if getattr(item, "type", None) == "message" and item.role == "user":
                query = item.text_content or ""
                break
        ctx = chat_ctx.copy()
        ctx.add_message(role="system", content=self.retrieve(query))
        buf = ""
        spoken: List[str] = []
        dropped: List[Dict[str, Any]] = []

        def emit(sentence: str) -> Optional[str]:
            ok, bad = check_sentence(sentence, self._allowed)
            if ok:
                spoken.append(sentence)
                return sentence
            dropped.append({"sentence_chars": len(sentence), "numbers": sorted(bad)})
            return None

        async for chunk in Agent.default.llm_node(self, ctx, tools, model_settings):
            delta = chunk if isinstance(chunk, str) else (chunk.delta.content if getattr(chunk, "delta", None) and chunk.delta.content else "")
            if not delta:
                continue
            buf += delta
            while True:
                m = _SENT_END.search(buf)
                if not m:
                    break
                sent, buf = buf[: m.end()], buf[m.end():]
                out = emit(sent)
                if out:
                    yield out
        if buf.strip():
            out = emit(buf)
            if out:
                yield out
        if not spoken:
            fallback = self.cfg.get("fallback", "Sariyaana number ennidam illai. CM helpline 1100-ku call pannunga.")
            spoken.append(fallback)
            yield fallback
        self.on_decision({
            "kind": "rag_turn",
            "user_text": query,
            "retrieved": self._retrieved,
            "allowed_numbers": sorted(self._allowed),
            "dropped_sentences": dropped,
            "tts_text": " ".join(spoken),
        })
