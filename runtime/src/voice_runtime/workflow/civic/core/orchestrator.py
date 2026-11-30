"""Civic turn loop: one caller turn in, one code-written reply out.

LiveKit owns audio, voice detection, end of turn and barge-in (runtime/). This module owns what is said:
privacy scrub and consent -> safety guard (P0/P1 hazards) -> NLU slot filling -> flow engine (slots, repair,
read-back, two-confirmation seal) -> jurisdiction lookup -> template reply -> case + outbox in SQLite.
No LLM decides state here (AGENTS.md I2).
"""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from voice_runtime.workflow.civic.adapters.llm import LocalTemplatePlannerLLM
from voice_runtime.workflow.civic.adapters.nlu import LocalEntityGraphNLU
from voice_runtime.workflow.civic.adapters.store import SQLiteCaseStore
from voice_runtime.workflow.civic.core.contracts import (
    AgentStep,
    AudioChunk,
    AuditLog,
    CaseRecord,
    CaseStatus,
    OutboxEvent,
    SideEffectClass,
    SpokenPlan,
    ToolCallSpec,
    TranscriptEvent,
    TurnState,
)
from voice_runtime.workflow.civic.core.flow_engine import BASE_SYSTEM_PROMPT, DeclarativeFlowEngine, FlowSessionState
from voice_runtime.workflow.civic.core.mcp_and_tools import AgentToolsAndMCPManager
from voice_runtime.workflow.civic.core.privacy_firewall import PrivacyFirewall
from voice_runtime.workflow.civic.core.safety_guard import SafetyGuard, SafetyVerdict
from voice_runtime.workflow.civic.core.sentiment import CallerSentimentAnalyzer
from voice_runtime.workflow.civic.core.speech_normalizer import SpeechNormalizer
from voice_runtime.workflow.civic.core.tool_engine import DynamicToolEngine
from voice_runtime.workflow.civic.core.turn_coordinator import TurnCoordinator, strip_punctuation
from voice_runtime.workflow.civic.draft import render_petition


class KeytermSink:
    """Collects the key terms the flow wants for the next answer.

    Build 5 pushed these into its own batch ASR. In v6 LiveKit owns speech-to-text; the civic agent
    reads `active_keyterms` after each turn and hands them to the Sarvam STT stream.
    """

    def __init__(self) -> None:
        self.active_keyterms: List[str] = []

    def set_keyterms(self, keyterms: List[str]) -> None:
        self.active_keyterms = list(keyterms)[:50]


@dataclass
class TurnResult:
    session_id: str
    epoch: int
    state: str
    display_text: str
    tts_text: str
    speaking_rate: float
    spoken_chunks: List[str]
    audio_chunks_b64_count: int
    active_agent_id: str = "intake_primary"
    sentiment: Dict[str, Any] = field(default_factory=dict)
    tools_invoked: List[Dict[str, Any]] = field(default_factory=list)
    working_memory: Dict[str, Any] = field(default_factory=dict)
    safety_verdict: Optional[Dict[str, Any]] = None
    transcript_provenance: Optional[Dict[str, Any]] = None
    filled_slots: Dict[str, Any] = field(default_factory=dict)
    missing_slots: List[str] = field(default_factory=list)
    draft_revision: int = 1
    confirmation_count: int = 0
    case_id: Optional[str] = None
    case_status: Optional[str] = None
    redactions_applied: List[str] = field(default_factory=list)
    stage_timings_ms: Dict[str, float] = field(default_factory=dict)
    dropped_stale: bool = False
    needs_disambiguation: bool = False
    call_ended: bool = False
    # v6: the turn made no progress (NLU found nothing for the active goal); the agent picks the repair wording
    was_fallback: bool = False
    active_goal: Optional[str] = None


class VoiceOrchestrator:
    def __init__(
        self,
        workflow_cfg: Dict[str, Any],
        locale_cfg: Dict[str, Any],
        vocab_pack: Dict[str, Any],
        channel_cfg: Dict[str, Any],
        store: SQLiteCaseStore,
        nlu: Optional[LocalEntityGraphNLU] = None,
        llm: Optional[Any] = None,
        metrics: Optional[Any] = None,
        tracer: Optional[Any] = None,
        tools_mcp: Optional[AgentToolsAndMCPManager] = None,
        tool_engine: Optional[DynamicToolEngine] = None,
    ) -> None:
        self.workflow_cfg = workflow_cfg
        self.locale_cfg = locale_cfg
        self.vocab_pack = vocab_pack
        self.channel_cfg = channel_cfg
        self.store = store

        # Audio front end, VAD, end of turn, ASR and TTS now live in LiveKit Agents (root causes 1-3).
        self.asr = KeytermSink()
        self.nlu = nlu or LocalEntityGraphNLU(vocab_pack, locale_cfg)
        self.llm = llm or LocalTemplatePlannerLLM()
        self.normalizer = SpeechNormalizer(locale_cfg, vocab_pack)
        self.privacy = PrivacyFirewall(locale_cfg)
        self.safety = SafetyGuard(locale_cfg)
        self.flow = DeclarativeFlowEngine(workflow_cfg, locale_cfg)
        self.sentiment = CallerSentimentAnalyzer()
        self.tools_mcp = tools_mcp or AgentToolsAndMCPManager()
        self.tool_engine = tool_engine or DynamicToolEngine()
        self.metrics = metrics
        self.tracer = tracer

        self._register_builtin_read_tools()

        self.affirmative = {strip_punctuation(p) for p in locale_cfg.get("affirmative_phrases", ["yes", "confirm"])}
        self.readback_accept = {strip_punctuation(p) for p in locale_cfg.get("readback_accept_phrases", ["aama", "seri", "ஆமா", "ஆமாங்க", "சரி", "yes", "ok"])}
        self.seal_phrases = {strip_punctuation(p) for p in locale_cfg.get("seal_phrases", ["உறுதி", "முறுதி", "முருதி", "உருதி", "urudhi", "uruthi", "confirm", "confirmed"])}
        self.negative = {strip_punctuation(p) for p in locale_cfg.get("negative_phrases", ["no", "cancel", "change", "இல்ல", "தப்பு", "நிறுத்துங்க"])}

        self._coordinators: Dict[str, TurnCoordinator] = {}
        self._flow_states: Dict[str, FlowSessionState] = {}
        self._cases: Dict[str, CaseRecord] = {}
        self._oov_diffs: List[Dict[str, Any]] = []

    def _register_builtin_read_tools(self) -> None:
        async def lookup_jurisdiction(args: Dict[str, Any]) -> Dict[str, Any]:
            loc = str(args.get("location_address", "")).lower()
            cat = str(args.get("category", ""))
            for j in self.vocab_pack.get("entity_aliases", {}).get("jurisdictions", []):
                if any(al.lower() in loc for al in j.get("aliases", [])):
                    return {
                        "jurisdiction": j["canonical"],
                        "target_agency": j.get("agency_map", {}).get(cat) if cat else None,
                    }
            return {"jurisdiction": None, "target_agency": None}

        async def check_duplicate_cases(args: Dict[str, Any]) -> Dict[str, Any]:
            loc = str(args.get("location_address", "")).lower()
            cat = str(args.get("category", "")).lower()
            existing = self.store.list_cases(limit=100)
            matches = [
                c.case_id
                for c in existing
                if str(c.slots.get("category", "")).lower() == cat
                and loc
                and loc in str(c.slots.get("location_address", "")).lower()
            ]
            return {"nearby_duplicates": len(matches), "sample_case_ids": matches[:3]}

        self.tool_engine.register("lookup_jurisdiction", lookup_jurisdiction)
        self.tool_engine.register("check_duplicate_cases", check_duplicate_cases)

    def get_coordinator(self, session_id: str) -> TurnCoordinator:
        if session_id not in self._coordinators:
            self._coordinators[session_id] = TurnCoordinator(self.locale_cfg)
        return self._coordinators[session_id]

    def get_flow_state(self, session_id: str) -> FlowSessionState:
        if session_id not in self._flow_states:
            self._flow_states[session_id] = FlowSessionState(session_id=session_id)
        return self._flow_states[session_id]

    def get_or_create_case(self, session_id: str) -> CaseRecord:
        if session_id not in self._cases:
            self._cases[session_id] = CaseRecord(
                session_id=session_id,
                channel_id=self.channel_cfg.get("channel_id", "generic_civic_portal_v1"),
            )
        return self._cases[session_id]

    def get_runtime_memory_snapshot(self, session_id: str) -> Dict[str, Any]:
        """Exposes full inspectable runtime Working Memory for the Studio Debugger."""
        tc = self.get_coordinator(session_id)
        st = self.get_flow_state(session_id)
        agent = self.tools_mcp.get_active_agent(session_id)
        return {
            "session_id": session_id,
            "active_agent": asdict(agent),
            "turn_state": tc.state.value,
            "epoch": tc.epoch,
            "active_keyterms": list(self.asr.active_keyterms),
            "slot_attempts": dict(st.slot_attempts),
            "digression_return_goal": st.digression_return_goal,
            "decomposed_intents": list(st.decomposed_intents),
            "needs_ui_or_handoff": st.needs_ui_or_handoff,
            "mission_state_card": self.flow.build_mission_state_card(st),
        }

    def hot_reload_vocab(self, new_pack: Dict[str, Any]) -> None:
        self.vocab_pack = new_pack
        self.nlu.hot_reload_vocab(new_pack)
        self.normalizer.update_vocab_pack(new_pack)

    def grant_consent(self, session_id: str) -> None:
        self.privacy.grant_consent(session_id)
        self.store.append_audit(
            AuditLog(
                audit_id=f"AUD-{uuid.uuid4().hex[:8]}",
                session_id=session_id,
                actor_role="caller",
                action="CONSENT_GRANTED",
                details_redacted={"consent_granted": True},
            )
        )

    def withdraw_consent_and_wipe(self, session_id: str) -> Dict[str, Any]:
        self.privacy.withdraw_consent(session_id)
        self.sentiment.reset_session(session_id)
        tc = self.get_coordinator(session_id)
        new_epoch = tc.bump_epoch("consent_withdrawn")
        self._flow_states.pop(session_id, None)
        self._cases.pop(session_id, None)
        purged = self.store.purge_session_transient_data(session_id)
        self.store.append_audit(
            AuditLog(
                audit_id=f"AUD-{uuid.uuid4().hex[:8]}",
                session_id=session_id,
                actor_role="caller",
                action="CONSENT_WITHDRAWN_WIPE",
                details_redacted={"purged_drafts": purged, "epoch": new_epoch},
            )
        )
        return {"wiped": True, "purged_drafts": purged, "epoch": new_epoch}

    async def process_utterance(
        self,
        session_id: str,
        transcript: TranscriptEvent,
        injected_text_turn: bool = False,
        slot_hints: Optional[Dict[str, Any]] = None,
    ) -> TurnResult:
        t_start = time.monotonic()
        tc = self.get_coordinator(session_id)
        st = self.get_flow_state(session_id)
        case = self.get_or_create_case(session_id)
        active_agent = self.tools_mcp.get_active_agent(session_id)
        timings: Dict[str, float] = {}
        tools_invoked_log: List[Dict[str, Any]] = []

        # 1. Consent gate
        if not self.privacy.assert_consent(session_id):
            msg = self.locale_cfg.get("conversational_persona", {}).get("consent_prompt", "Hi there—before we get started, is it okay if I note down your details to prepare this grievance for you?")
            plan = self.normalizer.normalize(msg)
            return TurnResult(
                session_id=session_id,
                epoch=tc.epoch,
                state=tc.state.value,
                display_text=msg,
                tts_text=" ".join(plan.chunks),
                speaking_rate=plan.speaking_rate,
                spoken_chunks=list(plan.chunks),
                audio_chunks_b64_count=0,
                active_agent_id=active_agent.agent_id,
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st),
            )

        # 2. HUMAN_HANDOFF invariant
        if tc.state == TurnState.HUMAN_HANDOFF:
            return TurnResult(
                session_id=session_id,
                epoch=tc.epoch,
                state=tc.state.value,
                display_text="",
                tts_text="",
                speaking_rate=1.0,
                spoken_chunks=[],
                audio_chunks_b64_count=0,
                active_agent_id=active_agent.agent_id,
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st),
            )

        turn_epoch = tc.epoch
        tc.enter_thinking()
        raw_text = transcript.asr_final or transcript.asr_raw

        # 3. Pre-LLM Privacy Firewall & Real-Time Caller Sentiment
        t_priv = time.monotonic()
        scrub_res = self.privacy.scrub(raw_text)
        sent = self.sentiment.analyze(session_id, scrub_res.redacted_text)
        timings["privacy_ms"] = round((time.monotonic() - t_priv) * 1000.0, 2)

        # 4. Global P0/P1 Safety Interrupt across ALL states (auto-transfers to emergency_triage subagent)
        t_safe = time.monotonic()
        verdict: SafetyVerdict = await self.safety.evaluate(raw_text)
        timings["safety_ms"] = round((time.monotonic() - t_safe) * 1000.0, 2)
        if verdict.triggered:
            st.p0_active = True
            self.tools_mcp.transfer_to_agent(session_id, "emergency_triage", verdict.rule_code, case.slots)
            active_agent = self.tools_mcp.get_active_agent(session_id)
            case.slots["safety_rule"] = verdict.rule_code
            case.slots["emergency_number"] = verdict.emergency_number
            self.store.save_case_and_outbox(case)
            plan = self.normalizer.normalize(verdict.spoken_response, is_critical_readback=False)
            chunks = []  # L2: transport streams TTS once (no duplicate synthesis in orchestrator)
            mem = self.get_runtime_memory_snapshot(session_id)
            self.store.record_turn(
                session_id=session_id,
                epoch=turn_epoch,
                active_agent_id=active_agent.agent_id,
                asr_raw_redacted=scrub_res.redacted_text,
                normalized_redacted=scrub_res.redacted_text,
                agent_display_text=verdict.spoken_response,
                sentiment_label=sent.label,
                frustration_score=sent.frustration_score,
                was_fallback=False,
                safety_triggered=True,
                tools_invoked=[{"name": "transfer_to_agent", "target": "emergency_triage"}],
                timings=timings,
                working_memory=mem,
            )
            self.store.append_audit(
                AuditLog(
                    audit_id=f"AUD-{uuid.uuid4().hex[:8]}",
                    session_id=session_id,
                    actor_role="system_safety",
                    action="SAFETY_INTERRUPT",
                    details_redacted={"rule_code": verdict.rule_code, "priority": verdict.priority},
                )
            )
            return TurnResult(
                session_id=session_id,
                epoch=turn_epoch,
                state=tc.state.value,
                display_text=verdict.spoken_response,
                tts_text=" ".join(plan.chunks),
                speaking_rate=plan.speaking_rate,
                spoken_chunks=list(plan.chunks),
                audio_chunks_b64_count=len(chunks),
                active_agent_id=active_agent.agent_id,
                sentiment=asdict(sent),
                working_memory=mem,
                safety_verdict={
                    "triggered": True,
                    "priority": verdict.priority,
                    "rule_code": verdict.rule_code,
                    "emergency_number": verdict.emergency_number,
                },
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st),
                case_id=case.case_id,
                case_status=case.status.value,
                stage_timings_ms=timings,
            )

        # 5. NLU & Entity Graph Resolution + Multi-Intent Decomposition
        t_nlu = time.monotonic()
        current_goal, current_kind, in_confirm = self.flow.compute_next_goal(st)
        tc.set_slot_context(current_kind, in_critical_confirmation=in_confirm)
        resolution = self.nlu.resolve(transcript, active_slot=current_goal)
        if slot_hints:
            # v6: an LLM's reading of the same words (runtime/agents/civic_understand.py), already checked by the
            # agent (closed category list, place grounded in what was said). It only fills what the keyword NLU
            # missed, or replaces a generic place it marked; everything after this is the same validated path.
            override = set(slot_hints.get("_override", ()))
            for k, v in slot_hints.items():
                if k.startswith("_") or v in (None, ""):
                    continue
                if k not in resolution.validated_slots or k in override:
                    resolution.validated_slots[k] = v
            resolution.provenance["llm_hints"] = sorted(k for k in slot_hints if not k.startswith("_"))
        multi = self.flow.decompose_compound_intents(
            resolution.normalized, self.vocab_pack.get("entity_aliases", {}).get("categories", [])
        )
        if multi:
            st.decomposed_intents = multi
        timings["nlu_ms"] = round((time.monotonic() - t_nlu) * 1000.0, 2)
        if resolution.provenance.get("caller_language") == "en":
            st.caller_language = "en"

        persona_cfg = self.locale_cfg.get("conversational_persona", {})
        cleaned_raw = strip_punctuation(raw_text)

        # L45: Voice human-transfer acceptance ("மனுஷங்ககிட்ட பேசணும்", "connect a human", "மனித உதவியாளர்")
        if any(tok in raw_text.lower() for tok in ("மனுஷங்க", "மனித உதவியாளர்", "connect a human", "talk to a human", "human agent", "operator")):
            # v6: no human queue exists in this build; say so instead of claiming a transfer (I7 honesty)
            msg = persona_cfg.get("human_unavailable_ta", "இது சோதனை சேவை, இப்போது மனித உதவியாளர் யாரும் இல்லை. நீங்க இங்கேயே சொல்லலாம், இல்ல திரையில் தட்டச்சு செய்யலாம்.")
            plan = self.normalizer.normalize(msg)
            mem = self.get_runtime_memory_snapshot(session_id)
            self.store.record_turn(
                session_id, turn_epoch, active_agent.agent_id, scrub_res.redacted_text,
                self.privacy.scrub(resolution.normalized).redacted_text, self.privacy.scrub(msg).redacted_text,
                sent.label, sent.frustration_score, False, False, [], timings, mem,
            )
            return TurnResult(
                session_id=session_id, epoch=turn_epoch, state=tc.state.value,
                display_text=msg, tts_text=" ".join(plan.chunks), speaking_rate=1.1,
                spoken_chunks=list(plan.chunks), audio_chunks_b64_count=0,
                active_agent_id=active_agent.agent_id, sentiment=asdict(sent), working_memory=mem,
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st), case_id=case.case_id, case_status=case.status.value,
                stage_timings_ms=timings,
            )

        # L12 & E8: Post-seal closing words -> short goodbye + call_ended=True (never move case status backwards!)
        if st.sealed:
            if any(w in cleaned_raw.split() or w in raw_text.lower() for w in ("nandri", "நன்றி", "thanks", "thank you", "bye", "வணக்கம்", "ok bye")):
                msg = persona_cfg.get("goodbye_ta", "நன்றி, வணக்கம்!") if st.caller_language != "en" else "Thank you, goodbye!"
                plan = self.normalizer.normalize(msg)
                mem = self.get_runtime_memory_snapshot(session_id)
                self.store.record_turn(
                    session_id, turn_epoch, active_agent.agent_id, scrub_res.redacted_text,
                    self.privacy.scrub(resolution.normalized).redacted_text, self.privacy.scrub(msg).redacted_text,
                    sent.label, sent.frustration_score, False, False, [{"name": "end_call", "ok": True}], timings, mem,
                )
                return TurnResult(
                    session_id=session_id, epoch=turn_epoch, state=TurnState.LISTENING.value,
                    display_text=msg, tts_text=" ".join(plan.chunks), speaking_rate=1.1,
                    spoken_chunks=list(plan.chunks), audio_chunks_b64_count=0,
                    active_agent_id=active_agent.agent_id, sentiment=asdict(sent), working_memory=mem,
                    filled_slots={k: v.value for k, v in st.filled_slots.items()},
                    missing_slots=[], draft_revision=st.draft_revision, confirmation_count=st.confirmation_count,
                    case_id=case.case_id, case_status=case.status.value, stage_timings_ms=timings, call_ended=True,
                )

        # L43: Reject non-Tamil/non-Latin Indic scripts (Gujarati, Devanagari, etc.)
        if resolution.provenance.get("other_script_rejected"):
            msg = persona_cfg.get("other_script_ta", "சரியாக கேட்கவில்லை, தமிழ் அல்லது ஆங்கிலத்தில் மறுபடியும் சொல்லுங்க.")
            plan = self.normalizer.normalize(msg)
            mem = self.get_runtime_memory_snapshot(session_id)
            return TurnResult(
                session_id=session_id, epoch=turn_epoch, state=TurnState.LISTENING.value,
                display_text=msg, tts_text=" ".join(plan.chunks), speaking_rate=1.1,
                spoken_chunks=list(plan.chunks), audio_chunks_b64_count=0,
                active_agent_id=active_agent.agent_id, sentiment=asdict(sent), working_memory=mem,
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st), draft_revision=st.draft_revision,
                confirmation_count=st.confirmation_count, case_id=case.case_id, case_status=case.status.value,
                stage_timings_ms=timings,
            )

        # L13: Greeting & mic-check ("Hello, நான் பேசுறது கேக்குதா?")
        if not resolution.validated_slots and any(g in raw_text.lower() for g in ("கேக்குதா", "கேக்குதுங்களா", "can you hear", "hello", "வணக்கம்")):
            msg = persona_cfg.get("greeting_ta", "கேக்குது, சொல்லுங்க — என்ன பிரச்சனை?")
            plan = self.normalizer.normalize(msg)
            mem = self.get_runtime_memory_snapshot(session_id)
            return TurnResult(
                session_id=session_id, epoch=turn_epoch, state=TurnState.LISTENING.value,
                display_text=msg, tts_text=" ".join(plan.chunks), speaking_rate=1.1,
                spoken_chunks=list(plan.chunks), audio_chunks_b64_count=0,
                active_agent_id=active_agent.agent_id, sentiment=asdict(sent), working_memory=mem,
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st), draft_revision=st.draft_revision,
                confirmation_count=st.confirmation_count, stage_timings_ms=timings,
            )

        if resolution.unsupported_jurisdiction:
            msg = self.locale_cfg.get("conversational_persona", {}).get("unsupported_jurisdiction_prompt", "It sounds like that spot might be just outside our municipal boundary. Is there a nearby ward or landmark inside the city limits I should check instead?")
            plan = self.normalizer.normalize(msg)
            mem = self.get_runtime_memory_snapshot(session_id)
            self.store.record_turn(
                session_id, turn_epoch, active_agent.agent_id, scrub_res.redacted_text,
                self.privacy.scrub(resolution.normalized).redacted_text, msg, sent.label,
                sent.frustration_score, True, False, [], timings, mem,
            )
            return TurnResult(
                session_id=session_id,
                epoch=turn_epoch,
                state=TurnState.LISTENING.value,
                display_text=msg,
                tts_text=" ".join(plan.chunks),
                speaking_rate=plan.speaking_rate,
                spoken_chunks=list(plan.chunks),
                audio_chunks_b64_count=0,
                active_agent_id=active_agent.agent_id,
                sentiment=asdict(sent),
                working_memory=mem,
                transcript_provenance=resolution.provenance,
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st),
                redactions_applied=scrub_res.redactions_applied,
                stage_timings_ms=timings,
            )

        # 1-level digression stack
        digression_reply = self.flow.handle_digression(st, scrub_res.redacted_text)
        if digression_reply and not resolution.validated_slots:
            plan = self.normalizer.normalize(digression_reply)
            chunks = []  # L2: transport streams TTS once (no duplicate synthesis in orchestrator)
            tc.state = TurnState.LISTENING
            mem = self.get_runtime_memory_snapshot(session_id)
            self.store.record_turn(
                session_id, turn_epoch, active_agent.agent_id, scrub_res.redacted_text,
                self.privacy.scrub(resolution.normalized).redacted_text, digression_reply, sent.label,
                sent.frustration_score, False, False, [], timings, mem,
            )
            return TurnResult(
                session_id=session_id,
                epoch=turn_epoch,
                state=tc.state.value,
                display_text=digression_reply,
                tts_text=" ".join(plan.chunks),
                speaking_rate=plan.speaking_rate,
                spoken_chunks=list(plan.chunks),
                audio_chunks_b64_count=len(chunks),
                active_agent_id=active_agent.agent_id,
                sentiment=asdict(sent),
                working_memory=mem,
                transcript_provenance=resolution.provenance,
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st),
                redactions_applied=scrub_res.redactions_applied,
                stage_timings_ms=timings,
            )

        # D3: Multi-ward ambiguous area (e.g. bare Anna Nagar / Velachery) -> apply non-ambiguous slots & ask Tamil disambiguation
        if resolution.needs_disambiguation and resolution.provenance.get("disambiguation_prompt_ta"):
            safe_updates = {
                k: (v, max(transcript.conf, 0.85))
                for k, v in resolution.validated_slots.items()
                if k not in ("ward", "zone", "jurisdiction")
            }
            if safe_updates:
                self.flow.apply_slot_patch(st, safe_updates, source="voice")
            msg = str(resolution.provenance["disambiguation_prompt_ta"])
            plan = self.normalizer.normalize(msg)
            chunks = []  # L2: transport streams TTS once (no duplicate synthesis in orchestrator)
            tc.state = TurnState.LISTENING
            mem = self.get_runtime_memory_snapshot(session_id)
            self.store.record_turn(
                session_id, turn_epoch, active_agent.agent_id, scrub_res.redacted_text,
                self.privacy.scrub(resolution.normalized).redacted_text, msg, sent.label,
                sent.frustration_score, False, False, [], timings, mem,
            )
            return TurnResult(
                session_id=session_id,
                epoch=turn_epoch,
                state=tc.state.value,
                display_text=msg,
                tts_text=" ".join(plan.chunks),
                speaking_rate=plan.speaking_rate,
                spoken_chunks=list(plan.chunks),
                audio_chunks_b64_count=len(chunks),
                active_agent_id=active_agent.agent_id,
                sentiment=asdict(sent),
                working_memory=mem,
                transcript_provenance=resolution.provenance,
                filled_slots={k: v.value for k, v in st.filled_slots.items()},
                missing_slots=self.flow.missing_slots(st),
                draft_revision=st.draft_revision,
                confirmation_count=st.confirmation_count,
                redactions_applied=scrub_res.redactions_applied,
                stage_timings_ms=timings,
                needs_disambiguation=True,
            )

        # Apply extracted slots
        slot_updates: Dict[str, Tuple[Any, float]] = {
            k: (v, max(transcript.conf, 0.85)) for k, v in resolution.validated_slots.items()
        }
        patch_diff = self.flow.apply_slot_patch(st, slot_updates, source="voice")

        # 6. LIVE Pillar 5 DynamicToolEngine parallel read-only execution!
        combined_slots = {k: v.value for k, v in st.filled_slots.items()}
        if "jurisdiction" in combined_slots and "category" in combined_slots and "target_agency" not in combined_slots:
            for _j in self.vocab_pack.get("entity_aliases", {}).get("jurisdictions", []):
                if _j["canonical"] == combined_slots["jurisdiction"]:
                    _ag = _j.get("agency_map", {}).get(combined_slots["category"])
                    if _ag:
                        self.flow.apply_slot_patch(st, {"target_agency": (_ag, 0.95)}, source="derived")
                        combined_slots["target_agency"] = _ag
                    break
            if "target_agency" not in combined_slots:
                _sw = self.nlu.statewide.resolve(str(combined_slots.get("location_address", "")), category=str(combined_slots["category"]))
                if _sw.resolved and _sw.department:
                    self.flow.apply_slot_patch(st, {"target_agency": (_sw.department, 0.92)}, source="derived")
                    combined_slots["target_agency"] = _sw.department
        ro_specs: List[ToolCallSpec] = []
        if "location_address" in combined_slots and ("jurisdiction" not in combined_slots or "target_agency" not in combined_slots):
            ro_specs.append(
                ToolCallSpec(
                    name="lookup_jurisdiction",
                    arguments={"location_address": combined_slots["location_address"], "category": combined_slots.get("category", "")},
                    epoch=turn_epoch,
                    side_effect_class=SideEffectClass.READ_ONLY,
                )
            )
        if "location_address" in combined_slots and "category" in combined_slots and not st.duplicate_checked:
            st.duplicate_checked = True
            ro_specs.append(
                ToolCallSpec(
                    name="check_duplicate_cases",
                    arguments={"location_address": combined_slots["location_address"], "category": combined_slots["category"]},
                    epoch=turn_epoch,
                    side_effect_class=SideEffectClass.READ_ONLY,
                )
            )

        if ro_specs:
            t_tool = time.monotonic()
            tc.enter_tool_pending()
            outcomes = await self.tool_engine.execute_parallel_readonly(ro_specs, tc.is_epoch_current)
            timings["tools_ms"] = round((time.monotonic() - t_tool) * 1000.0, 2)
            derived_updates: Dict[str, Tuple[Any, float]] = {}
            for o in outcomes:
                tools_invoked_log.append(
                    {"name": o.name, "ok": o.ok, "coalesced": o.coalesced, "latency_ms": o.latency_ms, "result": o.result}
                )
                if o.ok and o.name == "lookup_jurisdiction" and o.result:
                    if o.result.get("jurisdiction") and "jurisdiction" not in combined_slots:
                        derived_updates["jurisdiction"] = (o.result["jurisdiction"], 0.92)
                    if o.result.get("target_agency") and "target_agency" not in combined_slots:
                        derived_updates["target_agency"] = (o.result["target_agency"], 0.95)
            if derived_updates:
                self.flow.apply_slot_patch(st, derived_updates, source="derived")

        # E2, L10, L11, L20, L21, L25, L42: Separate read-back accept vs seal vs protest/stop repair
        was_fallback = False
        repair_override_msg: Optional[str] = None
        cleaned_utt = strip_punctuation(raw_text)
        is_seal_word = any(p == cleaned_utt or f" {p} " in f" {cleaned_utt} " for p in self.seal_phrases)
        is_readback_yes = any(p == cleaned_utt or f" {p} " in f" {cleaned_utt} " for p in self.readback_accept)
        is_protest_or_stop = (
            bool(resolution.provenance.get("is_protest"))
            or tc.is_stop_cue(raw_text)
            or any(p == cleaned_utt or f" {p} " in f" {cleaned_utt} " for p in self.negative)
        )

        if current_goal == "confirm_draft" and not patch_diff["updated"]:
            if is_seal_word:
                self.flow.record_confirmation(st, True)
                st.readback_accepted = True
                st.protest_count = 0
                self.store.append_audit(
                    AuditLog(
                        audit_id=f"AUD-{uuid.uuid4().hex[:8]}",
                        session_id=session_id,
                        actor_role="caller",
                        action="CONFIRMATION_RECORDED",
                        details_redacted={"count": st.confirmation_count, "revision": st.draft_revision},
                    )
                )
            elif is_protest_or_stop:
                self.flow.record_confirmation(st, False)
                st.readback_accepted = False
                st.protest_count += 1
                if st.protest_count >= 3:
                    repair_override_msg = persona_cfg.get("repair_handoff_ta", "சரிங்க, திரையில் தட்டச்சு செய்யலாம், இல்ல மாற்ற வேண்டியதை இங்கேயே சொல்லுங்க.")
                elif st.protest_count == 2:
                    repair_override_msg = "எந்த விவரத்தை மாற்ற வேண்டும் என்று சுருக்கமா சொல்லுங்க — இடம் அல்லது பிரச்சனையா?"
                elif any(w in raw_text.lower() for w in ("இடம்", "place", "location", "address")):
                    repair_override_msg = persona_cfg.get("repair_ask_place_ta", "மன்னிக்கவும், சரியான இடம் எங்கே என்று சொல்லுங்க?")
                else:
                    repair_override_msg = persona_cfg.get("repair_ask_ta", "மன்னிக்கவும், எது தவறாக உள்ளது — இடம் அல்லது பிரச்சனையா?")
            elif is_readback_yes:
                # E2/L11/L21: Casual yes-words accept read-back, NEVER increment seal confirmation_count!
                st.readback_accepted = True
                st.protest_count = 0
            else:
                was_fallback = True
        elif not patch_diff["updated"] and current_goal not in ("confirm_draft", "seal_draft"):
            self.flow.record_slot_attempt(st, current_goal)
            was_fallback = True

        # L37: Update state-scoped Tamil ASR keyterms dynamically
        if current_goal == "confirm_draft":
            self.asr.set_keyterms(["உறுதி", "இல்ல", "நிறுத்துங்க", "இடம் தப்பு"])
        else:
            self.asr.set_keyterms(["தெருவிளக்கு", "சாக்கடை", "குப்பை", "குடிநீர்", "பள்ளம்", "உறுதி", "நிறுத்துங்க"])

        next_goal, next_kind, next_confirm = self.flow.compute_next_goal(st)
        tc.set_slot_context(next_kind, in_critical_confirmation=next_confirm)
        self.asr.set_keyterms(self.vocab_pack.get("asr_keyterms", {}).get(next_goal, []))

        # Sync case record; seal & commit OutboxEvent atomically on double confirmation
        case.slots = {k: v.value for k, v in st.filled_slots.items()}
        case.draft_revision = st.draft_revision
        case.confirmation_count = st.confirmation_count

        # L33: Always bind case.channel_id to the resolved channel slot (never stuck on global active_channel)
        slot_channel = case.slots.get("fallback_channel")
        if slot_channel:
            case.channel_id = str(slot_channel)
        if patch_diff["updated"]:
            self.store.append_audit(
                AuditLog(
                    audit_id=f"AUD-{uuid.uuid4().hex[:8]}",
                    session_id=session_id,
                    actor_role="system",
                    action="DRAFT_REVISION_UPDATED",
                    details_redacted={"revision": st.draft_revision, "updated_slots": patch_diff["updated"]},
                )
            )
        if next_goal == "seal_draft" and not st.sealed:
            ok, _reason = self.flow.authorize_tool_execution(st, "seal_grievance_draft")
            if ok:
                case.status = CaseStatus.APPROVED
                case.formal_petition = render_petition(case.slots, case.case_id, case.draft_revision)
                outbox = OutboxEvent(
                    case_id=case.case_id,
                    draft_revision=case.draft_revision,
                    idempotency_key=case.idempotency_key(),
                    payload={"case_id": case.case_id, "channel_id": case.channel_id, "draft_revision": case.draft_revision},
                )
                self.store.save_case_and_outbox(case, outbox)
                st.sealed = True
                self.store.append_audit(
                    AuditLog(
                        audit_id=f"AUD-{uuid.uuid4().hex[:8]}",
                        session_id=session_id,
                        actor_role="system",
                        action="DRAFT_SEALED",
                        details_redacted={"case_id": case.case_id, "channel_id": case.channel_id, "revision": case.draft_revision},
                    )
                )
                tools_invoked_log.append({"name": "seal_grievance_draft", "ok": True, "case_id": case.case_id})
        elif not st.sealed:
            self.store.save_case_and_outbox(case)

        # 7. Reasoning / LLM Fast Path (uses active subagent's system prompt + sentiment context)
        t_llm = time.monotonic()
        state_card = self.flow.build_mission_state_card(st)
        state_card["next_prompt"] = self.flow.prompt_for_goal(st, next_goal, is_fallback=was_fallback)
        state_card["was_fallback"] = was_fallback
        state_card["just_updated"] = bool(patch_diff["updated"])
        state_card["just_updated_keys"] = patch_diff["updated"]
        state_card["is_tamil_locale"] = str(self.locale_cfg.get("language_code", "")).startswith("ta")
        state_card["locale_persona"] = self.locale_cfg.get("conversational_persona", {})
        state_card["category_labels_ta"] = self.locale_cfg.get("category_labels_ta", {})
        state_card["landmark_labels_ta"] = self.locale_cfg.get("landmark_labels_ta", {})
        state_card["agency_labels_ta"] = self.locale_cfg.get("agency_labels_ta", {})
        state_card["caller_language"] = st.caller_language
        if "contact_phone" in patch_diff["updated"] and "contact_phone" in st.filled_slots:
            raw_ph = "".join(ch for ch in str(st.filled_slots["contact_phone"].value) if ch.isdigit())
            state_card["grouped_phone_readback"] = f"{raw_ph[:5]} {raw_ph[5:]}" if len(raw_ph) == 10 else raw_ph
        state_card["natural_acknowledgements"] = self.locale_cfg.get("conversational_persona", {}).get("natural_acknowledgements", [])
        state_card["caller_sentiment"] = sent.label
        sys_prompt = active_agent.system_prompt or BASE_SYSTEM_PROMPT
        step: AgentStep = await self.llm.plan_turn(
            system_prompt=sys_prompt,
            mission_state_card=state_card,
            redacted_user_text=scrub_res.redacted_text,
            allowed_tools=self.flow.allowed_tools(st),
            epoch=turn_epoch,
        )
        timings["llm_ttft_ms"] = round((time.monotonic() - t_llm) * 1000.0, 2)

        display_text = repair_override_msg if repair_override_msg else step.display_text
        tts_source_text = repair_override_msg if repair_override_msg else (step.tts_text or step.display_text)
        if sent.recommend_human_handoff and next_goal != "seal_draft":
            bridges = self.locale_cfg.get("conversational_persona", {}).get("frustration_empathy_bridges", ["I hear how frustrating this has been—if you would rather speak with a human supervisor right away, just say the word."])
            display_text = f"{bridges[len(st.recent_openers) % len(bridges)]} {display_text}"

        if step.state_patch.get("opener_used"):
            st.recent_openers.append(step.state_patch["opener_used"])

        if not tc.is_epoch_current(turn_epoch):
            return TurnResult(
                session_id=session_id,
                epoch=tc.epoch,
                state=tc.state.value,
                display_text="",
                tts_text="",
                speaking_rate=1.0,
                spoken_chunks=[],
                audio_chunks_b64_count=0,
                active_agent_id=active_agent.agent_id,
                dropped_stale=True,
                stage_timings_ms=timings,
            )

        # 8. Speech Normalizer & First-Chunk Streaming TTS
        t_tts = time.monotonic()
        plan: SpokenPlan = self.normalizer.normalize(tts_source_text, is_critical_readback=step.is_critical_readback)
        effective_rate = 0.75 if step.is_critical_readback else 1.1
        tc.enter_speaking()
        audio_chunks: List[AudioChunk] = []  # L2: transport handles single TTS synthesis
        timings["tts_ms"] = round((time.monotonic() - t_tts) * 1000.0, 2)
        timings["total_server_ms"] = round((time.monotonic() - t_start) * 1000.0, 2)

        if tc.is_epoch_current(turn_epoch):
            tc.state = TurnState.LISTENING

        # 9. Persist Turn + Runtime Working Memory to SQLite & emit Telemetry
        mem = self.get_runtime_memory_snapshot(session_id)
        self.store.record_turn(
            session_id=session_id,
            epoch=turn_epoch,
            active_agent_id=active_agent.agent_id,
            asr_raw_redacted=scrub_res.redacted_text,
            normalized_redacted=self.privacy.scrub(resolution.normalized).redacted_text,
            agent_display_text=self.privacy.scrub(display_text).redacted_text,
            sentiment_label=sent.label,
            frustration_score=sent.frustration_score,
            was_fallback=was_fallback,
            safety_triggered=False,
            tools_invoked=tools_invoked_log,
            timings=timings,
            working_memory=mem,
        )

        if self.metrics:
            self.metrics.observe_stage("nlu", timings["nlu_ms"])
            self.metrics.observe_stage("llm_ttft", timings["llm_ttft_ms"])
            self.metrics.observe_stage("tts", timings["tts_ms"])
            self.metrics.inc_counter("voice_turns_total", {"channel": case.channel_id})
        if self.tracer:
            self.tracer.record_span(
                name="voice.turn",
                trace_id=f"tr-{uuid.uuid4().hex[:12]}",
                duration_ms=timings["total_server_ms"],
                attributes={
                    "epoch": turn_epoch,
                    "active_goal": next_goal,
                    "active_agent": active_agent.agent_id,
                    "sentiment": sent.label,
                    "tools_count": len(tools_invoked_log),
                    "redacted_count": len(scrub_res.redactions_applied),
                },
            )

        return TurnResult(
            session_id=session_id,
            epoch=turn_epoch,
            state=tc.state.value,
            display_text=display_text,
            tts_text=" ".join(plan.chunks),
            speaking_rate=effective_rate,
            spoken_chunks=list(plan.chunks),
            audio_chunks_b64_count=len(audio_chunks),
            active_agent_id=active_agent.agent_id,
            sentiment=asdict(sent),
            tools_invoked=tools_invoked_log,
            working_memory=mem,
            transcript_provenance=resolution.provenance,
            filled_slots=case.slots,
            missing_slots=self.flow.missing_slots(st),
            draft_revision=st.draft_revision,
            confirmation_count=st.confirmation_count,
            case_id=case.case_id,
            case_status=case.status.value,
            redactions_applied=scrub_res.redactions_applied,
            stage_timings_ms=timings,
            was_fallback=was_fallback,
            active_goal=next_goal,
        )
