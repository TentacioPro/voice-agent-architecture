"""Immutable data contracts and abstract interfaces for Open-Voice-Drafter.

Every pipeline stage communicates exclusively through these typed, immutable models
so that media transport, DSP, VAD, ASR, NLU, LLM, TTS, storage, and telemetry
adapters remain 100% vendor-agnostic and compute-agnostic.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class SlotKind(str, Enum):
    YES_NO = "YES_NO"
    SHORT_CHOICE = "SHORT_CHOICE"
    FREE_TEXT = "FREE_TEXT"
    DIGITS = "DIGITS"
    ADDRESS = "ADDRESS"


class TurnState(str, Enum):
    LISTENING = "LISTENING"
    ENDPOINTING = "ENDPOINTING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    TOOL_PENDING = "TOOL_PENDING"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"


class ResponseSchedule(str, Enum):
    SILENT = "SILENT"
    WHEN_IDLE = "WHEN_IDLE"
    INTERRUPT = "INTERRUPT"


class CaseStatus(str, Enum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    DISPATCHING = "DISPATCHING"
    CHANNEL_OPENED = "CHANNEL_OPENED"
    REPORTED_BY_USER = "REPORTED_BY_USER"
    VERIFIED = "VERIFIED"


class SideEffectClass(str, Enum):
    READ_ONLY = "read_only"
    MUTATION = "mutation"


class ExecutionPolicy(str, Enum):
    NON_BLOCKING = "NON_BLOCKING"
    BLOCKING = "BLOCKING"


@dataclass(frozen=True)
class AudioFrame:
    """Raw inbound audio frame with explicit provenance."""
    pcm: bytes
    rate_hz: int
    ch: int
    codec: str
    seq: int
    capture_monotonic_ns: int = field(default_factory=time.monotonic_ns)


@dataclass(frozen=True)
class TranscriptEvent:
    """Immutable multi-layer transcript provenance record."""
    asr_raw: str
    asr_final: str
    is_final: bool
    conf: float
    speech_end_ns: int
    emitted_ns: int = field(default_factory=time.monotonic_ns)
    epoch: int = 0
    narrowband: bool = False


@dataclass(frozen=True)
class EntityCandidate:
    entity_type: str
    entity_id: str
    canonical: str
    score: float
    matched_alias: str


@dataclass(frozen=True)
class EntityResolution:
    normalized: str
    candidates: Tuple[EntityCandidate, ...]
    validated_slots: Dict[str, Any]
    provenance: Dict[str, Any]
    needs_disambiguation: bool = False
    unsupported_jurisdiction: bool = False


@dataclass(frozen=True)
class ToolCallSpec:
    name: str
    arguments: Dict[str, Any]
    epoch: int
    side_effect_class: SideEffectClass = SideEffectClass.READ_ONLY
    execution_policy: ExecutionPolicy = ExecutionPolicy.NON_BLOCKING
    response_schedule: ResponseSchedule = ResponseSchedule.WHEN_IDLE
    idempotency_key: Optional[str] = None

    def args_hash(self) -> str:
        payload = json.dumps(self.arguments, sort_keys=True, default=str)
        return hashlib.sha256(f"{self.name}:{payload}".encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class AgentStep:
    display_text: str
    tts_text: str
    tool_calls: Tuple[ToolCallSpec, ...] = ()
    state_patch: Dict[str, Any] = field(default_factory=dict)
    is_critical_readback: bool = False
    epoch: int = 0


@dataclass(frozen=True)
class SpokenPlan:
    chunks: Tuple[str, ...]
    speaking_rate: float
    pronunciation_applied: Tuple[str, ...] = ()


@dataclass(frozen=True)
class AudioChunk:
    pcm: bytes
    seq: int
    epoch: int
    sample_rate_hz: int = 16000
    generated_monotonic_ns: int = field(default_factory=time.monotonic_ns)


@dataclass(frozen=True)
class AttachmentRecord:
    attachment_id: str
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    consent_verified: bool


@dataclass
class CaseRecord:
    case_id: str = field(default_factory=lambda: f"CASE-{uuid.uuid4().hex[:10].upper()}")
    session_id: str = ""
    status: CaseStatus = CaseStatus.DRAFT
    draft_revision: int = 1
    confirmation_count: int = 0
    slots: Dict[str, Any] = field(default_factory=dict)
    formal_petition: str = ""
    channel_id: str = "generic_civic_portal_v1"
    attachments: List[AttachmentRecord] = field(default_factory=list)
    cluster_id: Optional[str] = None
    external_ref: Optional[str] = None
    external_ref_verified: bool = False
    handoff_package: Optional[Dict[str, Any]] = None
    created_at_utc: float = field(default_factory=time.time)
    updated_at_utc: float = field(default_factory=time.time)

    def idempotency_key(self) -> str:
        raw = f"{self.case_id}:{self.draft_revision}:{self.channel_id}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass
class OutboxEvent:
    event_id: str = field(default_factory=lambda: f"OUT-{uuid.uuid4().hex[:10].upper()}")
    case_id: str = ""
    draft_revision: int = 1
    idempotency_key: str = ""
    event_type: str = "DISPATCH_GRIEVANCE"
    payload: Dict[str, Any] = field(default_factory=dict)
    status: str = "PENDING"  # PENDING | PROCESSING | COMPLETED | DLQ
    attempts: int = 0
    last_error: Optional[str] = None
    created_at_utc: float = field(default_factory=time.time)


@dataclass(frozen=True)
class AuditLog:
    audit_id: str
    session_id: str
    actor_role: str
    action: str
    details_redacted: Dict[str, Any]
    created_at_utc: float = field(default_factory=time.time)


# ---------------------------------------------------------------------------
# Pluggable Hexagonal Adapter Interfaces
# ---------------------------------------------------------------------------

class EntityResolverAdapter(ABC):
    @abstractmethod
    def resolve(self, transcript: TranscriptEvent, active_slot: Optional[str] = None) -> EntityResolution:
        ...


class LLMAdapter(ABC):
    @abstractmethod
    async def plan_turn(
        self,
        system_prompt: str,
        mission_state_card: Dict[str, Any],
        redacted_user_text: str,
        allowed_tools: List[str],
        epoch: int,
    ) -> AgentStep:
        ...


class CaseStoreAdapter(ABC):
    @abstractmethod
    def save_case_and_outbox(self, case: CaseRecord, outbox: Optional[OutboxEvent] = None) -> None:
        ...

    @abstractmethod
    def get_case(self, case_id: str) -> Optional[CaseRecord]:
        ...

    @abstractmethod
    def list_cases(self, limit: int = 50) -> List[CaseRecord]:
        ...

    @abstractmethod
    def fetch_pending_outbox(self, limit: int = 10) -> List[OutboxEvent]:
        ...

    @abstractmethod
    def update_outbox(self, event: OutboxEvent) -> None:
        ...

    @abstractmethod
    def append_audit(self, entry: AuditLog) -> None:
        ...

    @abstractmethod
    def list_audits(self, session_id: Optional[str] = None, limit: int = 50) -> List[AuditLog]:
        ...
