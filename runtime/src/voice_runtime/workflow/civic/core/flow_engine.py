"""Dynamic, Goal-Directed Flow Engine (Soft Compass, Zero Hardcoded Scripts).

The YAML workflow & dependency DAG act strictly as a *navigational compass* for the agent,
never forcing a robotic interrogation order:
- Any slot added/edited in the Visual DAG Editor is automatically picked up without code changes
- Digression answers are loaded dynamically from locale_cfg['digression_topics']
- Fallback guidance rotates through varied, empathetic, human-sounding phrasings from locale_cfg
- Prefix-cache-friendly system prompt instructs the LLM to converse naturally like a helpful human
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from voice_runtime.workflow.civic.core.contracts import SlotKind

BASE_SYSTEM_PROMPT = (
    "You are a warm, calm, naturally conversational voice assistant helping a citizen report a civic issue. "
    "Treat the Mission State Card at the end of this prompt strictly as a gentle compass—never as a rigid script. "
    "Follow the caller's natural flow, acknowledge what they just shared in your own words, mirror their language or code-mix, "
    "and weave at most ONE natural follow-up question in 1 to 2 short spoken sentences. "
    "Never read out internal field names, markdown, emojis, or robotic error messages."
)


@dataclass
class SlotValue:
    value: Any
    confidence: float
    source: str  # voice | ui_patch | derived


@dataclass
class FlowSessionState:
    session_id: str
    filled_slots: Dict[str, SlotValue] = field(default_factory=dict)
    slot_attempts: Dict[str, int] = field(default_factory=dict)
    draft_revision: int = 1
    confirmation_count: int = 0
    confirmed_revision: Optional[int] = None
    active_goal: Optional[str] = None
    digression_return_goal: Optional[str] = None
    recent_openers: List[str] = field(default_factory=list)
    recent_fallbacks: List[str] = field(default_factory=list)
    decomposed_intents: List[Dict[str, Any]] = field(default_factory=list)
    needs_ui_or_handoff: bool = False
    sealed: bool = False
    readback_accepted: bool = False
    protest_count: int = 0
    duplicate_checked: bool = False
    caller_language: str = 'ta'
    p0_active: bool = False


class DeclarativeFlowEngine:
    def __init__(self, workflow_cfg: Dict[str, Any], locale_cfg: Optional[Dict[str, Any]] = None) -> None:
        self.workflow_id: str = workflow_cfg.get("workflow_id", "grievance_intake_v1")
        self.slots_cfg: Dict[str, Dict[str, Any]] = workflow_cfg.get("slots", {})
        self.dependency_graph: Dict[str, List[str]] = workflow_cfg.get("dependency_graph", {})
        self.tools_cfg: Dict[str, Dict[str, Any]] = workflow_cfg.get("tools", {})
        conf = workflow_cfg.get("confirmation_policy", {})
        self.required_confirmations: int = int(conf.get("required_confirmations", 2))
        self.critical_readback_slots: Set[str] = set(conf.get("critical_readback_slots", []))
        self.locale_cfg: Dict[str, Any] = locale_cfg or {}

    def required_slot_names(self) -> List[str]:
        return [name for name, cfg in self.slots_cfg.items() if cfg.get("required", False)]

    def missing_slots(self, state: FlowSessionState) -> List[str]:
        return [name for name in self.required_slot_names() if name not in state.filled_slots]

    def slot_kind(self, slot_name: Optional[str]) -> SlotKind:
        if not slot_name or slot_name not in self.slots_cfg:
            return SlotKind.FREE_TEXT
        raw = self.slots_cfg[slot_name].get("kind", "FREE_TEXT")
        return SlotKind(raw)

    def decompose_compound_intents(self, text: str, category_aliases: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        lowered = (text or "").lower()
        matched: List[Dict[str, str]] = []
        seen: Set[str] = set()
        for entry in category_aliases:
            cid = entry["id"]
            if cid in seen:
                continue
            for al in entry.get("aliases", []):
                if re.search(rf"\b{re.escape(al.lower())}\b", lowered):
                    matched.append({"category": cid, "matched_phrase": al})
                    seen.add(cid)
                    break
        return matched if len(matched) >= 2 else []

    def compute_next_goal(self, state: FlowSessionState) -> Tuple[str, SlotKind, bool]:
        """Selects the next gentle goal dynamically from the declarative schema."""
        missing = self.missing_slots(state)
        if missing:
            for s in missing:
                if not self.slots_cfg[s].get("derived", False):
                    state.active_goal = s
                    return s, self.slot_kind(s), False
            state.active_goal = missing[0]
            return missing[0], self.slot_kind(missing[0]), False

        if state.confirmation_count < self.required_confirmations:
            state.active_goal = "confirm_draft"
            return "confirm_draft", SlotKind.YES_NO, True

        state.active_goal = "seal_draft"
        return "seal_draft", SlotKind.YES_NO, True

    def apply_slot_patch(
        self,
        state: FlowSessionState,
        updates: Dict[str, Tuple[Any, float]],
        source: str = "voice",
    ) -> Dict[str, List[str]]:
        updated_keys: List[str] = []
        invalidated_keys: List[str] = []

        for slot_name, (val, conf) in updates.items():
            if slot_name not in self.slots_cfg or val is None or val == "":
                continue
            min_conf = float(self.slots_cfg[slot_name].get("min_confidence", 0.5))
            if source == "voice" and conf < min_conf:
                continue

            prev = state.filled_slots.get(slot_name)
            changed = prev is not None and prev.value != val

            state.filled_slots[slot_name] = SlotValue(value=val, confidence=conf, source=source)
            state.slot_attempts[slot_name] = 0
            updated_keys.append(slot_name)

            if changed:
                queue = deque(self.dependency_graph.get(slot_name, []))
                visited: Set[str] = set()
                while queue:
                    dep = queue.popleft()
                    if dep in visited:
                        continue
                    visited.add(dep)
                    if dep == "draft_revision":
                        state.draft_revision += 1
                    elif dep == "confirmation_count":
                        state.confirmation_count = 0
                        state.confirmed_revision = None
                    elif dep in state.filled_slots and dep not in updates:
                        del state.filled_slots[dep]
                        invalidated_keys.append(dep)
                    for nxt in self.dependency_graph.get(dep, []):
                        queue.append(nxt)

        return {"updated": updated_keys, "invalidated": invalidated_keys}

    def record_confirmation(self, state: FlowSessionState, affirmed: bool) -> int:
        if not affirmed:
            state.confirmation_count = 0
            state.confirmed_revision = None
            return 0
        if state.confirmed_revision != state.draft_revision:
            state.confirmation_count = 1
            state.confirmed_revision = state.draft_revision
        else:
            state.confirmation_count += 1
        return state.confirmation_count

    def record_slot_attempt(self, state: FlowSessionState, slot_name: str) -> str:
        count = state.slot_attempts.get(slot_name, 0) + 1
        state.slot_attempts[slot_name] = count
        if count == 1:
            return "gentle_clarify"
        if count == 2:
            return "conversational_reframe"
        state.needs_ui_or_handoff = True
        return "warm_handoff_or_ui"

    def handle_digression(self, state: FlowSessionState, user_text: str) -> Optional[str]:
        """Dynamic 1-level digression stack driven strictly by locale_cfg['digression_topics']."""
        lowered = (user_text or "").lower().strip()
        topics = self.locale_cfg.get("digression_topics", [])
        if not topics:
            # Sensible fallback only if locale_cfg was passed empty in isolated unit tests
            topics = [
                {"keywords": ["privacy", "safe", "who sees"], "answer": "Your personal details stay masked in logs and only go to the assigned civic department."},
                {"keywords": ["cost", "free"], "answer": "This grievance service is completely free."},
                {"keywords": ["how long", "sla"], "answer": "Most municipal departments acknowledge reports within 24 to 48 hours."},
            ]
        for topic in topics:
            if any(kw.lower() in lowered for kw in topic.get("keywords", [])):
                state.digression_return_goal = state.active_goal
                bridge = self.prompt_for_goal(state, state.digression_return_goal)
                is_ta = str(self.locale_cfg.get("language_code", "")).startswith("ta")
                if is_ta:
                    prefix = self.locale_cfg.get("conversational_persona", {}).get("digression_bridge", "தொடரலாம் — ")
                    return f"{topic['answer']} {prefix}{bridge}"
                return f"{topic['answer']} Whenever you're ready, {bridge[0].lower() + bridge[1:] if bridge else ''}"
        return None

    def allowed_tools(self, state: FlowSessionState) -> List[str]:
        missing = set(self.missing_slots(state))
        filled = set(state.filled_slots.keys())
        allowed: List[str] = []
        for tool_name, cfg in self.tools_cfg.items():
            if cfg.get("requires_all_required_slots", False) and missing:
                continue
            req_conf = int(cfg.get("requires_confirmations", 0))
            if req_conf > 0:
                if state.confirmation_count < req_conf or state.confirmed_revision != state.draft_revision:
                    continue
            if "allowed_when_missing" in cfg and not any(m in missing for m in cfg["allowed_when_missing"]):
                continue
            if "allowed_when_filled" in cfg and not all(f in filled for f in cfg["allowed_when_filled"]):
                continue
            allowed.append(tool_name)
        return allowed

    def authorize_tool_execution(self, state: FlowSessionState, tool_name: str) -> Tuple[bool, str]:
        if tool_name not in self.tools_cfg:
            return False, f"unknown_tool:{tool_name}"
        if tool_name not in self.allowed_tools(state):
            return False, f"prerequisites_not_met_for:{tool_name}"
        return True, "authorized"

    def _pick_non_repeating(self, pool: List[str], recent: List[str]) -> str:
        for item in pool:
            if item not in recent[-3:]:
                recent.append(item)
                return item
        chosen = pool[len(recent) % len(pool)]
        recent.append(chosen)
        return chosen

    def prompt_for_goal(self, state: FlowSessionState, goal: Optional[str], is_fallback: bool = False) -> str:
        """Generates a warm, varied, config-driven natural prompt or fallback (zero robotic IVR phrasing)."""
        persona = self.locale_cfg.get("conversational_persona", {})
        conf_prompts = persona.get("confirmation_prompts", {})

        loc = state.filled_slots.get("location_address")
        cat = state.filled_slots.get("category")
        agency = state.filled_slots.get("target_agency")
        loc_str = str(loc.value) if loc else ("நீங்கள் சொன்ன இடம்" if str(self.locale_cfg.get("language_code", "")).startswith("ta") else "the spot you mentioned")
        cat_labels_ta = self.locale_cfg.get("category_labels_ta", {})
        is_ta = str(self.locale_cfg.get("language_code", "")).startswith("ta")
        if is_ta:
            cat_str = cat_labels_ta.get(str(cat.value), "புகார்") if cat else "உங்கள் புகார்"
        else:
            cat_str = str(cat.value).replace("_", " ") if cat else "your issue"
        agency_str = str(agency.value) if agency else ("நகராட்சி" if str(self.locale_cfg.get("language_code", "")).startswith("ta") else "the local municipal team")

        dur = state.filled_slots.get("duration")
        dur_part = f", {dur.value}" if dur else ""
        if state.caller_language == "en":
            en_cat = str(cat.value).replace("_", " ") if cat else "civic"
            en_loc = str(loc.value) if loc else "the location you mentioned"
            if not goal or goal == "confirm_draft":
                if state.confirmation_count == 0 and not state.readback_accepted:
                    return f"I've noted a {en_cat} issue near {en_loc}{dur_part}. Is that right?"
                if state.confirmation_count == 0:
                    return "Thanks. Please say confirm twice to seal your draft."
                return f"First confirmation noted. Please say confirm once more for revision {state.draft_revision}."
            if goal == "seal_draft":
                return "All set. Your petition draft is ready for you to submit via the portal or helpline 1913."

        if not goal or goal == "confirm_draft":
            if state.confirmation_count == 0 and not state.readback_accepted:
                tpl = conf_prompts.get(
                    "first",
                    "{location} பகுதியில் {category} புகார்{duration_part}. சரியா?",
                )
            elif state.confirmation_count == 0 and state.readback_accepted:
                tpl = conf_prompts.get(
                    "ask_seal",
                    "நன்றி. புகாரை உறுதி செய்ய 'உறுதி' என்று இரண்டு முறை சொல்லுங்க.",
                )
            else:
                tpl = conf_prompts.get(
                    "second",
                    "முதல் உறுதி கிடைத்தது. பதிப்பு {revision} இறுதி செய்ய இன்னும் ஒருமுறை 'உறுதி' சொல்லுங்க.",
                )
            return tpl.format(
                category=cat_str,
                location=loc_str,
                agency=agency_str,
                duration_part=dur_part,
                revision=state.draft_revision,
            )

        if goal == "seal_draft":
            tpl = conf_prompts.get(
                "sealed_handoff",
                "முடிந்தது! உங்கள் புகார் வரைவு தயார் — நீங்க போர்டல் வழியாக அல்லது 1913-ல் சமர்ப்பிக்கலாம்.",
            )
            return tpl.format(agency=agency_str, revision=state.draft_revision)

        cfg = self.slots_cfg.get(goal, {})
        ta_labels = {"category": "பிரச்சனை", "location_address": "இடம்", "issue_description": "விவரம்"}
        label = ta_labels.get(goal, goal.replace("_", " ")) if is_ta else goal.replace("_", " ")
        base_q = cfg.get("prompt", f"Could you share your {label}?")
        rephrase_q = cfg.get("rephrase_prompt", f"In your own words, what is the {label}?")
        attempts = state.slot_attempts.get(goal, 0)

        if not is_fallback and attempts == 0:
            return base_q

        fb_cfg = persona.get("natural_fallbacks", {})
        if attempts >= 3:
            pool = fb_cfg.get(
                "attempt_3_plus",
                [
                    "It seems the line is making that tough to catch—feel free to type {label} right on your screen, or tell me if you'd like a human teammate.",
                    "I don't want to keep making you repeat yourself. You can drop {label} into the form on screen, or I can connect you to a person.",
                ],
            )
            tpl = self._pick_non_repeating(pool, state.recent_fallbacks)
            return tpl.format(label=label, question=base_q, rephrase=rephrase_q)

        if attempts == 2:
            pool = fb_cfg.get(
                "attempt_2",
                [
                    "No worries at all—let's try it another way. {rephrase}",
                    "The audio might be a little tricky there. {rephrase}",
                ],
            )
            tpl = self._pick_non_repeating(pool, state.recent_fallbacks)
            return tpl.format(label=label, question=base_q, rephrase=rephrase_q)

        pool = fb_cfg.get(
            "attempt_1",
            [
                "Sorry, I missed a bit of that—{question}",
                "I want to make sure I get that right for you. {question}",
            ],
        )
        tpl = self._pick_non_repeating(pool, state.recent_fallbacks)
        q_lower = base_q[0].lower() + base_q[1:] if base_q else base_q
        return tpl.format(label=label, question=base_q, question_lower=q_lower, rephrase=rephrase_q)

    def build_mission_state_card(self, state: FlowSessionState) -> Dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "guidance_mode": "soft_compass_not_rigid_script",
            "draft_revision": state.draft_revision,
            "confirmation_count": state.confirmation_count,
            "required_confirmations": self.required_confirmations,
            "suggested_next_goal": state.active_goal,
            "filled_slots": {
                k: ("[REDACTED]" if self.slots_cfg.get(k, {}).get("pii") else v.value)
                for k, v in state.filled_slots.items()
            },
            "missing_goals": self.missing_slots(state),
            "decomposed_intents": state.decomposed_intents,
            "recent_openers": state.recent_openers[-4:],
            "allowed_tools": self.allowed_tools(state),
        }
