"""Agent one: NammaKural civic grievance agent.

Architecture `civic_flow`: deterministic dialogue. Build 5's flow engine, NLU, safety guard,
privacy firewall and double-confirm seal decide every reply in code; no LLM writes the words.
LiveKit Agents supplies streaming STT/TTS, VAD, end of turn and barge-in around it.

Honesty rules kept from build 5 and tightened here:
- a sealed case is SEALED, never "submitted": it goes to the post-call outbox, which only a
  separate worker drains, and sandbox sends stop at SENT with sandbox=true;
- the seal needs two spoken confirmations, counted by the flow engine, not by a model;
- nothing is recorded before spoken consent, and "no" wipes the session.
"""

from __future__ import annotations

import difflib
import logging
import re
import unicodedata
from typing import Any, AsyncIterable, Callable, Dict, Optional

from livekit.agents import Agent, llm
from livekit.agents.voice import ModelSettings

from voice_runtime.voice.agents import civic_repair as rp
from voice_runtime.voice.agents import civic_understand as cu
from voice_runtime.voice.agents.code_only_llm import CodeOnlyLLM
from voice_runtime.workflow.civic.core.contracts import TranscriptEvent
from voice_runtime.workflow.civic.draft import SLOT_LABELS, build_draft
from voice_runtime.workflow.civic.engine import CivicEngine

log = logging.getLogger("civic-agent")

_PUNCT = re.compile(r"[\s\.,!?।'\"-]+")

CONSENT_YES = {"ஆமாம்", "ஆமாங்க்", "aamam", "amam", "ok", "okay", "சரிதான்", "aama", "ama", "aamaa", "sari", "seri", "ok", "okay", "yes", "sure", "ஆமா", "ஆமாங்க", "ஆம்", "சரி", "சரிங்க", "சொல்லுங்க", "பண்ணுங்க"}
CONSENT_NO = {"no", "venda", "vendam", "illa", "illai", "வேண்டாம்", "இல்ல", "இல்லை", "முடியாது"}


def _norm(text: str) -> str:
    return _PUNCT.sub(" ", unicodedata.normalize("NFC", text or "").lower()).strip()


def consent_answer(text: str) -> Optional[bool]:
    """True/False for a clear yes/no, None when the reply is neither (ask again)."""
    toks = _norm(text).split()
    words = set(toks)
    # A refusal must be a short answer. "இல்ல இல்ல, மூணு நாளா எரியல" is a complaint, not a "no" (v6 voice probe).
    if words & CONSENT_NO and len(toks) <= 3:
        return False
    if words & CONSENT_YES and len(toks) <= 4:
        return True
    return None


SEAL_EXACT = {"உறுதி", "urudhi", "uruthi", "urudi", "confirm", "confirmed", "கன்ஃபார்ம்", "கன்பார்ம்"}


def seal_near_miss(text: str, exact: Optional[set] = None) -> bool:
    """A short reply that sounds like உறுதி but isn't one. Never counted; the caller is asked again.

    Thresholds from what Sarvam produced for a synthetic "உறுதி" in v6 probes: உன்னோடி (0.33, starts with உ),
    உனதி (0.67), உருத்தி (0.67). Unrelated words stay below: நன்றி 0.40 (no உ), சரி 0.25, ஆமா 0.0.
    """
    toks = _norm(text).split()
    exact = (exact or set()) | SEAL_EXACT
    if not toks or len(toks) > 2 or any(t in exact for t in toks):
        return False
    w = max(toks, key=len)
    r = difflib.SequenceMatcher(None, w, "உறுதி").ratio()
    return r >= 0.5 or (w.startswith("உ") and r >= 0.3)


class CivicAgent(Agent):
    def __init__(
        self,
        *,
        call_id: str,
        config: Dict[str, Any],
        engine: CivicEngine,
        on_decision: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        super().__init__(instructions="Deterministic civic flow; replies come from code.", llm=CodeOnlyLLM())
        self.call_id = call_id
        self.cfg = config
        self.engine = engine
        self.on_decision = on_decision or (lambda d: None)
        self.consent_tries = 0
        self.ended = False
        self.screen_confirm_revision: Optional[int] = None
        self.last_decision: Dict[str, Any] = {}
        self.on_card: Callable[[Dict[str, Any]], None] = lambda c: None
        self.last_spoken: str = ""
        self.hazard: Optional[Dict[str, Any]] = None
        self.last_reading: Optional[Dict[str, Any]] = None
        self.meta_counts: Dict[str, int] = {}
        self.no_progress = 0
        aliases = (engine.orch.vocab_pack.get("entity_aliases") or {}).get("categories") or []
        self.category_aliases = [a for c in aliases for a in (c.get("aliases") or [])] + [str(c.get("canonical", "")).replace("_", " ") for c in aliases]

    @property
    def prompts(self) -> Dict[str, str]:
        return self.cfg.get("prompts", {})

    async def on_enter(self) -> None:
        self.last_spoken = self.prompts.get("consent", "வணக்கம்! உங்கள் புகாரை பதிவு செய்ய உங்கள் விவரங்களை குறித்துக்கொள்ளலாமா?")
        self.session.say(self.last_spoken)

    # ---- repair helpers (runtime/agents/civic_repair.py) ----

    def _bridge(self) -> str:
        """What the flow needs next, said after a meta answer."""
        if not self.engine.consent_given(self.call_id):
            return rp.CONSENT_BRIDGE_TA[self.meta_counts.get("_bridge", 0) % 2]
        st = self.engine.orch.get_flow_state(self.call_id)
        flow = self.engine.orch.flow
        if st.sealed:
            return "உங்கள் மனு வரைவு தயாராக இருக்கு. முடிக்க 'நன்றி' சொல்லுங்க."
        goal, _, _ = flow.compute_next_goal(st)
        if goal == "category" and not st.filled_slots:
            return "உங்க பிரச்சனை என்ன, எங்கே?"
        return flow.prompt_for_goal(st, goal)

    def _offered_human(self) -> bool:
        return any(w in (self.last_spoken or "") for w in ("இணைக்கவா", "மனித உதவியாளரிடம் இணை", "அதிகாரி உடன் இணை"))

    def _meta(self, text: str) -> Optional[Dict[str, Any]]:
        kind = rp.classify_meta(text, self.category_aliases, offered_human=self._offered_human())
        if not kind:
            return None
        n = self.meta_counts.get(kind, 0)
        self.meta_counts[kind] = n + 1
        reply = f"{rp.meta_reply(kind, n)} {self._bridge()}"
        self.meta_counts["_bridge"] = self.meta_counts.get("_bridge", 0) + 1
        d: Dict[str, Any] = {"kind": "meta_" + kind, "user_text": text, "tts_text": reply}
        if kind == "human":
            d["handoff_available"] = False  # no human queue exists in this build; never claim a transfer
        return d

    async def _understand(self, text: str) -> Optional[Dict[str, Any]]:
        """LLM reading -> checked slot hints, only while collecting and only when the keyword NLU misses."""
        self.last_reading = None
        if not cu.enabled(self.cfg) or len(rp.norm(text).split()) < 2:
            return None
        st = self.engine.orch.get_flow_state(self.call_id)
        flow = self.engine.orch.flow
        goal, _, _ = flow.compute_next_goal(st)
        if st.sealed or goal in ("confirm_draft", "seal_draft"):
            return None  # read-back and seal turns are code only (I2)
        known = {k: v.value for k, v in st.filled_slots.items()}
        ev = TranscriptEvent(asr_raw=text, asr_final=text, is_final=True, conf=0.9, speech_end_ns=0, epoch=0)
        known.update(self.engine.orch.nlu.resolve(ev, active_slot=goal).validated_slots)  # dry run, no state change
        if known.get("category") and known.get("location_address") and not cu.generic_place(known.get("location_address")):
            return None
        self.last_reading = await cu.read(text, self.cfg)
        return cu.hints_from(self.last_reading, text, known)

    def _repair(self, res: Dict[str, Any], text: str, confidence: Optional[float]) -> None:
        """Replace the flow's generic fallback with wording that follows the cause, escalating per attempt."""
        if not res.get("was_fallback"):
            self.no_progress = 0
            return
        self.no_progress += 1
        cause = rp.repair_cause(text, confidence)
        res["repair"] = {"cause": cause, "level": self.no_progress, "goal": res.get("active_goal")}
        res["tts_text"] = rp.repair_reply(res.get("active_goal"), self.no_progress, cause, text, res.get("tts_text") or "")

    def _no_repeat(self, d: Dict[str, Any]) -> None:
        """Never speak the same reply twice in a row: escalate instead."""
        if not rp.same_reply(d.get("tts_text"), self.last_spoken):
            return
        if not self.engine.consent_given(self.call_id):
            alts = rp.CONSENT_REASK_TA
        else:
            st = self.engine.orch.get_flow_state(self.call_id)
            if st.active_goal == "confirm_draft":
                alts = rp.CONFIRM_REPAIR_TA
            else:  # offer typing only after a failed repair; otherwise just show we're listening
                alts = rp.TYPE_TA + rp.STILL_LISTENING_TA if d.get("repair") else rp.STILL_LISTENING_TA + rp.TYPE_TA
        for alt in alts:
            if not rp.same_reply(alt, self.last_spoken):
                d["tts_text"], d["repeat_avoided"] = alt, True
                return

    async def handle_text(self, text: str, confidence: Optional[float] = None) -> Dict[str, Any]:
        """One caller turn -> one decision record. Shared by the voice path and the evals.

        `confidence` is the STT transcript confidence; None for typed text (never "couldn't hear")."""
        if self.ended:
            return {"kind": "ignored_after_end", "tts_text": ""}
        meta = self._meta(text)
        if meta:
            return self._emit(meta)
        if not self.engine.consent_given(self.call_id):
            ans = consent_answer(text)
            if ans is True:
                self.engine.grant_consent(self.call_id)
                d = {"kind": "consent_granted", "tts_text": self.prompts.get("after_consent", "கேக்குது, சொல்லுங்க — என்ன பிரச்சனை?")}
            elif ans is False:
                wipe = self.engine.withdraw_and_wipe(self.call_id)
                self.ended = True
                d = {"kind": "consent_refused", "wiped": wipe, "call_ended": True,
                     "tts_text": self.prompts.get("consent_refused", "சரிங்க, எதுவும் பதிவு செய்யவில்லை. நன்றி.")}
            else:
                self.consent_tries += 1
                if self.consent_tries >= int(self.cfg.get("consent_max_tries", 3)):
                    self.ended = True
                    d = {"kind": "consent_unclear_end", "call_ended": True,
                         "tts_text": self.prompts.get("consent_unclear_end", "ஒப்புதல் கிடைக்கவில்லை, அதனால் எதுவும் பதிவு செய்யவில்லை. நன்றி.")}
                else:
                    d = {"kind": "consent_reask", "tts_text": self.prompts.get("consent_reask", rp.CONSENT_REASK_TA[0])}
                    if not rp.norm(text) or (confidence is not None and confidence < rp.LOW_CONFIDENCE):
                        d["tts_text"] = f"{rp.UNHEARD_TA[0]} {d['tts_text']}"
            d["user_text"] = text
            return self._emit(d)
        st = self.engine.orch.get_flow_state(self.call_id)
        if st.active_goal == "confirm_draft" and not st.sealed and seal_near_miss(text, set(self.engine.orch.seal_phrases)):
            d = {"kind": "seal_unclear", "user_text": text, "confirmation_count": st.confirmation_count,
                 "tts_text": self.prompts.get("seal_unclear", "சரியா கேட்கல. 'உறுதி' அல்லது 'confirm' என்று சொல்லுங்க.")}
            return self._emit(d)
        hints = await self._understand(text)
        res = await self.engine.turn(self.call_id, text, confidence=0.9 if confidence is None else max(confidence, 0.0), hints=hints)
        if self.last_reading is not None:
            res["understanding"] = {"intent": self.last_reading.get("intent"), "ms": self.last_reading.get("ms"),
                                    "hints": sorted(k for k in (hints or {}) if not k.startswith("_"))}
        res["user_text"] = text
        res["kind"] = "flow_turn"
        li = (self.last_reading or {}).get("intent")
        if res.get("was_fallback") and li in ("help", "greeting", "hear_check", "human"):
            # STT garbles short meta turns ("ஹலோ கேக்குதா" -> "ஹலோ ஓகே கதா") past the regexes; the LLM's reading
            # still names the intent. Only the reply wording changes; no state comes from it.
            n = self.meta_counts.get(li, 0)
            self.meta_counts[li] = n + 1
            res["tts_text"], res["meta_from_llm"] = f"{rp.meta_reply(li, n)} {self._bridge()}", li
            if li == "human":
                res["handoff_available"] = False
        else:
            self._repair(res, text, confidence)
        if res.get("case_status") == "APPROVED" and res.get("case_id") and not getattr(self, "_sealed_sent", False):
            # hand the sealed case to the studio API exactly once; the post-call worker takes it from there
            self._sealed_sent = True
            res["sealed_case"] = self.engine.case(res["case_id"])
        if res.get("call_ended"):
            self.ended = True
        return self._emit(res)

    def _emit(self, d: Dict[str, Any]) -> Dict[str, Any]:
        self._no_repeat(d)
        if d.get("tts_text"):
            self.last_spoken = d["tts_text"]
        sv = d.get("safety_verdict") or {}
        if sv.get("priority") in ("P0", "P1") and sv.get("emergency_number"):
            # sticky for the call: the caller's screen keeps the emergency action until they dismiss it
            self.hazard = {"priority": sv["priority"], "rule_code": sv.get("rule_code"), "emergency_number": sv["emergency_number"],
                           "message_ta": d.get("tts_text") or ""}
        self.last_decision = d
        self.on_decision(d)
        self.on_card(self.card())
        return d

    # ---- screen controls (sent by the caller's page over LiveKit RPC) ----

    async def screen_consent(self) -> Dict[str, Any]:
        """Tapping "ஆமா, சம்மதம்" is the same consent as saying it (the opening says what is recorded)."""
        if self.engine.consent_given(self.call_id) or self.ended:
            return {"kind": "noop", "tts_text": ""}
        self.engine.grant_consent(self.call_id)
        return self._emit({"kind": "consent_granted", "source": "screen", "user_text": "[screen: consent]",
                           "tts_text": self.prompts.get("after_consent", "கேக்குது, சொல்லுங்க — என்ன பிரச்சனை?")})

    async def screen_confirm(self) -> Dict[str, Any]:
        """One screen confirmation per draft revision; the other must be spoken (AGENTS.md I2)."""
        if self.ended or not self.engine.consent_given(self.call_id):
            return {"kind": "noop", "tts_text": ""}
        st = self.engine.orch.get_flow_state(self.call_id)
        if st.sealed or st.active_goal != "confirm_draft":
            return self._emit({"kind": "screen_confirm_refused", "source": "screen", "user_text": "[screen: உறுதி]", "reason": "not at the confirm step",
                               "tts_text": self.prompts.get("confirm_too_early", "இன்னும் விவரங்கள் முழுமையாகவில்லை. முதலில் பிரச்சனையும் இடமும் சொல்லுங்க.")})
        if self.screen_confirm_revision == st.draft_revision:
            return self._emit({"kind": "screen_confirm_refused", "source": "screen", "user_text": "[screen: உறுதி]", "reason": "screen confirm already used for this revision",
                               "tts_text": self.prompts.get("say_seal_once", "திரையில் ஒருமுறை உறுதி செய்தீர்கள். இப்போது 'உறுதி' என்று ஒருமுறை சொல்லுங்க.")})
        self.screen_confirm_revision = st.draft_revision
        res = await self.engine.turn(self.call_id, "உறுதி")
        res.update(kind="flow_turn", source="screen", user_text="[screen: உறுதி]")
        if res.get("case_status") == "APPROVED" and res.get("case_id") and not getattr(self, "_sealed_sent", False):
            self._sealed_sent = True
            res["sealed_case"] = self.engine.case(res["case_id"])
        elif res.get("confirmation_count") == 1:
            res["tts_text"] = self.prompts.get("screen_confirm_then_say", "திரையில் உறுதி கிடைத்தது. இறுதி செய்ய 'உறுதி' அல்லது 'confirm' என்று ஒருமுறை சொல்லுங்க.")
        return self._emit(res)

    def card(self) -> Dict[str, Any]:
        """What the caller sees: collected facts, what's missing, the step, the draft or the sealed petition."""
        if not self.engine.consent_given(self.call_id):
            return {"stage": "ended" if self.ended else "consent", "facts": [], "missing": [], "can_confirm": False, "hazard": self.hazard}
        st = self.engine.orch.get_flow_state(self.call_id)
        slots = {k: v.value for k, v in st.filled_slots.items()}
        flow = self.engine.orch.flow
        missing = [{"key": k, "label_ta": SLOT_LABELS.get(k, (k, k))[1], "label_en": SLOT_LABELS.get(k, (k, k))[0]}
                   for k in flow.missing_slots(st) if not flow.slots_cfg.get(k, {}).get("derived")]
        case = self.engine.case(self.last_decision.get("case_id")) if self.last_decision.get("case_id") else None
        draft = build_draft(slots, case["case_id"] if case else None, st.draft_revision, sealed=bool(st.sealed))
        stage = "sealed" if st.sealed else ("confirm" if st.active_goal == "confirm_draft" else "collecting")
        return {"stage": stage, "facts": draft["facts"], "missing": missing, "revision": st.draft_revision,
                "confirmations": st.confirmation_count, "required": flow.required_confirmations,
                "can_confirm": stage == "confirm" and self.screen_confirm_revision != st.draft_revision,
                "screen_confirm_used": self.screen_confirm_revision == st.draft_revision,
                "subject_ta": draft["subject_ta"] if slots.get("category") else None,
                "petition": draft["text"] if st.sealed else None, "submission": draft["submission"] if st.sealed else None,
                "case_id": case["case_id"] if (case and st.sealed) else None, "hazard": self.hazard,
                "ended": self.ended}

    async def llm_node(
        self, chat_ctx: llm.ChatContext, tools: list, model_settings: ModelSettings
    ) -> AsyncIterable[str]:
        # The flow mutates case state, so each user message must be applied exactly once. LiveKit can run
        # llm_node more than once for the same message (preemptive generation, retries): replay the cached
        # decision instead of applying the turn again (seen as an intermittent CI failure).
        msg = next((i for i in reversed(chat_ctx.items) if getattr(i, "type", None) == "message" and i.role == "user"), None)
        key = (getattr(msg, "id", None), msg.text_content if msg else "")
        if getattr(self, "_last_key", None) == key and getattr(self, "_last_decision", None) is not None:
            d = self._last_decision
        else:
            conf = getattr(msg, "transcript_confidence", None) if msg else None
            d = await self.handle_text(key[1] or "", confidence=conf)
            self._last_key, self._last_decision = key, d
        reply = d.get("tts_text") or ""
        if reply:
            yield reply
        if d.get("call_ended"):
            # hang up after the goodbye has played; the session closes the room
            self.session.shutdown(drain=True)
