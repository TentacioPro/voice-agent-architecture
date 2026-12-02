"""Layer 3 seam: one call's revisioned grievance state, which Layer 2 consumes (D037, D041, D044).

`GrievanceSession` is the only owner of a call's state: consent, typed fields, the draft revision,
the confirmation ledger, routing, and the emergency verdict. Layer 2 sends text (and, later, checked
LLM slot readings) to `apply()` and reads an immutable `Snapshot` back. Every write names the revision
it was made against; a stale one raises `StaleRevision` and changes nothing. Turns on one session are
serialized, so two overlapping turns cannot both write the same revision.

Rules owned here:
- Emergency rules run first on every turn and every consent answer. A trigger holds the draft until the
  caller chooses to continue; a suppressed mention asks whether there is danger now (D026).
- Nothing is recorded before consent. Go-ahead words ("சொல்லுங்க", "ok sollunga") are not consent; an
  unclear answer asks again; a refusal wipes the session and its draft (D027).
- A seal needs two confirmations of the same revision, at most one of them from the screen, and exists
  only once it is saved. A sealed draft is frozen until an explicit correction: a correction verb or a
  negation from the locale data plus a value that differs from the sealed one. That bumps the revision
  and returns to the confirm step (D042).
- Aadhaar is redacted from text and readings before anything is stored or spoken (D027).
- Exact speech (consent, read-back, receipt, safety) comes from templates in data, per language profile.

The domain half (reading an utterance, the field schema, routing) is a `DomainPlugin`; the civic
grievance plug-in is `research.CivicPlugin`. `legacy` serves the ported orchestrator until the Layer 2
cycle: the old declarative flow keeps choosing the next goal, while consent, revisions, confirmations,
emergency, redaction, and storage still live here.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, field, replace
from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml

from voice_runtime.workflow.civic.core.contracts import CaseRecord
from voice_runtime.workflow.civic.core.flow_engine import DeclarativeFlowEngine, FlowSessionState, SlotValue
from voice_runtime.workflow.civic.core.privacy_firewall import AADHAAR_MARK, PrivacyFirewall
from voice_runtime.workflow.civic.core.safety_guard import SafetyGuard, SafetyVerdict
from voice_runtime.workflow.civic.draft_store import DraftStore, Lifecycle
from voice_runtime.workflow.civic.research import DATA_VERSION, CivicPlugin, DataRef, Place, RoutingResult
from voice_runtime.workflow.protocol import DomainPlugin, SessionProtocol

__all__ = [
    "Confirmation", "DataRef", "DomainPlugin", "DraftSaveFailed", "EmergencyVerdict", "Fact", "FieldState", "Goal",
    "GrievanceSession", "NotReady", "PlaceCandidate", "RoutingResult", "SessionProtocol", "Snapshot",
    "StaleRevision", "TurnEvidence", "default_locale",
]

FieldStatus = Literal["missing", "ambiguous", "tentative", "valid", "confirmed"]
ConsentState = Literal["pending", "granted", "refused"]
GoalKind = Literal["consent", "emergency_hold", "check_danger", "ask_field", "disambiguate", "confirm", "closing"]
Classifier = Callable[[str], Awaitable[SafetyVerdict]]

ASSETS = Path(__file__).resolve().parent / "assets"
GENERAL_REVIEW = "general_review"
GENERAL_ASKS = (
    {"slot": "location", "required_for": ["*"], "identifier": False},
    {"slot": "issue_detail", "required_for": ["*"], "identifier": False},
)
BASE_FIELDS = (
    "issue", "issue_detail", "location", "location_spoken", "location_landmark", "district", "local_body", "ward",
    "contact_phone", "caller_name",
)
PII_FIELDS = {"contact_phone", "caller_name"}
GROUNDING_FIELDS = {"issue", "district", "local_body"}  # values from data, not the caller's raw words
TEMPLATED = {"consent", "emergency_hold", "check_danger", "confirm", "closing"}
_PUNCT = re.compile(r"[\s.,!?।'\"\-]+")


class StaleRevision(Exception):
    """A reading or confirmation was made against a revision that is no longer current."""


class NotReady(Exception):
    """A confirmation arrived before the draft reached the confirm step."""


class DraftSaveFailed(Exception):
    """The draft store refused a write; nothing that depends on it (the seal, the receipt) happened."""


# Fields whose answer is the caller's own words: a bare reply to the question fills them.
BARE_ANSWER_FIELDS = ("location_landmark", "issue_detail")
# Yes-or-no fields: a spoken yes or no answers them.
YES_NO_FIELDS = ("contact_consent",)


@dataclass(frozen=True)
class TurnEvidence:
    text: str
    confidence: float = 0.9
    slot_readings: Mapping[str, Any] = field(default_factory=dict)
    source: str = "voice"


@dataclass(frozen=True)
class FieldState:
    name: str
    status: FieldStatus
    value: Any = None
    source: str | None = None
    candidates: tuple[Any, ...] = ()


@dataclass(frozen=True)
class Goal:
    kind: GoalKind
    field: str | None = None
    speech: Literal["template", "llm"] = "llm"
    template_id: str = ""


def goal(kind: GoalKind, field_name: str | None = None) -> Goal:
    """A goal with its speech mode: exact speech is always templated (D037, D043)."""
    if kind == "ask_field":
        tid = f"ask_field.{field_name}" if field_name in ("issue", "location", "location_landmark") else "ask_field.generic"
    else:
        tid = {
            "consent": "consent.ask", "emergency_hold": "emergency.hold", "check_danger": "check_danger.ask",
            "disambiguate": "disambiguate.location", "confirm": "confirm.readback", "closing": "closing.receipt",
        }[kind]
    return Goal(kind, field_name, "template" if kind in TEMPLATED else "llm", tid)


@dataclass(frozen=True)
class PlaceCandidate:
    district: str | None
    local_body: str | None
    level: str | None
    area_type: str | None
    score: float
    source: str
    lgd_code: str | None = None  # None unless a verified LGD pack is passed in (D048)
    lgd_name: str | None = None  # the LGD official name, never a recognition alias


@dataclass(frozen=True)
class Fact:
    key: str
    value: Any
    source: str
    labels: Mapping[str, str] = field(default_factory=dict)  # display text per language profile
    grounding: bool = False  # False for the caller's raw words: never proof that a place or office exists


@dataclass(frozen=True)
class EmergencyVerdict:
    triggered: bool = False
    priority: str = "NONE"
    rule_code: str = ""
    number: str = ""
    guidance_id: str = ""
    matched: str = ""
    suppressed: Literal["negated", "past"] | None = None
    new_this_turn: bool = False


@dataclass(frozen=True)
class Confirmation:
    revision: int
    spoken: int = 0
    screen: int = 0
    sealed: bool = False


@dataclass(frozen=True)
class Snapshot:
    call_id: str
    draft_id: str | None
    revision: int
    consent: ConsentState
    fields: Mapping[str, FieldState]
    next_goal: Goal
    place_candidates: tuple[PlaceCandidate, ...]
    speakable_facts: tuple[Fact, ...]
    routing: RoutingResult
    emergency: EmergencyVerdict
    confirmation: Confirmation
    lifecycle: Lifecycle
    redactions: tuple[str, ...] = ()
    turn_id: str = ""
    agent_version: str | None = None
    language: str = "ta"
    versions: Mapping[str, str] = field(default_factory=dict)

    @property
    def needs_disambiguation(self) -> bool:
        return self.next_goal.kind == "disambiguate"


@cache
def _yaml(rel: str) -> dict[str, Any]:
    return yaml.safe_load((ASSETS / rel).read_text(encoding="utf-8"))


def default_locale() -> dict[str, Any]:
    return _yaml(_yaml("config/providers.yaml")["active_locale"])


def prompts() -> dict[str, Any]:
    return _yaml("config/prompts/civic_prompts.yaml")


def _tokens(text: str) -> list[str]:
    return _PUNCT.sub(" ", unicodedata.normalize("NFC", text or "").casefold()).split()


def consent_answer(text: str, words: Mapping[str, list[str]]) -> bool | None:
    """True or False for an unambiguous yes or no; None asks again."""
    toks = _tokens(text)
    found = set(toks)
    yes = bool(found & {w.casefold() for w in words["yes"]})
    no = bool(found & {w.casefold() for w in words["no"]})
    go_ahead = {w.casefold() for w in words["go_ahead"]}
    if found & go_ahead or yes == no:  # go-ahead or hesitation, neither, or both ("yes no")
        return None
    if no:
        return False if len(toks) <= 3 else None  # "இல்ல இல்ல, மூணு நாளா எரியல" is a complaint, not a refusal
    return True if len(toks) <= 4 else None


def _has_phrase(text: str, phrases: list[str]) -> bool:
    toks = _tokens(text)
    joined = f" {' '.join(toks)} "
    return any(f" {' '.join(_tokens(p))} " in joined for p in phrases if p)


@dataclass
class LegacyBinding:
    """What the ported orchestrator shares with its sessions in legacy mode."""

    flow: DeclarativeFlowEngine
    channel_id: str = "generic_civic_portal_v1"


@dataclass
class _Ledger:
    spoken: int = 0
    screen: int = 0


class GrievanceSession:
    def __init__(
        self,
        call_id: str,
        *,
        store: DraftStore,
        classifier: Classifier | None = None,
        locale_cfg: dict[str, Any] | None = None,
        plugin: DomainPlugin | None = None,
        legacy: LegacyBinding | None = None,
        language: str = "ta",
        agent_version: str | None = None,
    ) -> None:
        self.call_id = call_id
        self.store = store
        self.locale_cfg = locale_cfg if locale_cfg is not None else default_locale()
        self.plugin: DomainPlugin = plugin or CivicPlugin()
        self.privacy = PrivacyFirewall(self.locale_cfg)
        self.safety = SafetyGuard(self.locale_cfg, async_hazard_hook=classifier)
        self.legacy = legacy
        self.language = language
        self.agent_version = agent_version
        self.versions = self._versions()
        self._lock = asyncio.Lock()
        self._reset()
        rec = store.get(call_id)
        if rec is not None:  # a draft exists only after consent: resume it (reconnect, new worker)
            self.consent: ConsentState = "granted"
            self._load(rec.draft_id, rec.revision, rec.payload)

    def _versions(self) -> dict[str, str]:
        providers = _yaml("config/providers.yaml")
        overlay = getattr(getattr(self.plugin, "router", None), "overlay", {}) or {}
        return {
            "locale": str(self.locale_cfg.get("version", "")),
            "vocabulary": str(_yaml(providers["active_vocab_pack"]).get("version", "")),
            "research": DATA_VERSION,
            "overlay": str(overlay.get("version", "")),
            "prompts": str(prompts().get("version", "")),
            "plugin": f"{self.plugin.name}@{self.plugin.version}",
        }

    # ---- state ----

    def _reset(self) -> None:
        self.consent = "pending"
        self._consent_source: str | None = None
        self.consent_tries = 0
        self.draft_id: str | None = None
        self._revision = 0
        self._turns = 0
        self._fields: dict[str, FieldState] = {}
        self._unanswered: dict[str, int] = {}  # how many replies in a row left an asked field unfilled
        self._place: Place | None = None
        self._place_candidates: tuple[Place, ...] = ()
        self._road_class = "local"
        self._precise = False
        self._ledger: dict[int, _Ledger] = {}
        self._sealed_revision: int | None = None
        self._emergency = EmergencyVerdict()
        self._new_emergency = False
        self._hold = False
        self._check_danger: EmergencyVerdict | None = None  # a suppressed mention, awaiting "is there danger now?"
        self._emergency_flag = False
        self._redactions: tuple[str, ...] = ()
        if self.legacy is not None:
            self.flow_state = FlowSessionState(session_id=self.call_id)
            self.case = CaseRecord(session_id=self.call_id, channel_id=self.legacy.channel_id)

    @property
    def turn_id(self) -> str:
        return f"{self.call_id}#{self._turns}" if self._turns else ""

    def _payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "consent": {"state": self.consent, "source": self._consent_source},
            "turn_id": self.turn_id,
            "turns": self._turns,
            "agent_version": self.agent_version,
            "language": self.language,
            "versions": self.versions,
            "fields": {k: asdict(f) for k, f in self._fields.items()},
            "place": asdict(self._place) if self._place else None,
            "road_class": self._road_class,
            "precise": self._precise,
            "ledger": {str(r): asdict(v) for r, v in self._ledger.items()},
            "sealed_revision": self._sealed_revision,
            "emergency": asdict(self._emergency),
            "hold": self._hold,
            "check_danger": asdict(self._check_danger) if self._check_danger else None,
            "emergency_flag": self._emergency_flag,
        }
        if self.legacy is not None:
            out["legacy_slots"] = {k: [v.value, v.confidence, v.source] for k, v in self.flow_state.filled_slots.items()}
            out["case_id"] = self.case.case_id
        return out

    def _load(self, draft_id: str, revision: int, p: dict[str, Any]) -> None:
        self.draft_id = draft_id
        self._revision = revision
        self._turns = p.get("turns", 0)
        self._consent_source = (p.get("consent") or {}).get("source")
        self._fields = {k: FieldState(**{**v, "candidates": tuple(v["candidates"])}) for k, v in p.get("fields", {}).items()}
        self._place = Place(**p["place"]) if p.get("place") else None
        self._road_class = p.get("road_class", "local")
        self._precise = p.get("precise", False)
        self._ledger = {int(r): _Ledger(**v) for r, v in p.get("ledger", {}).items()}
        self._sealed_revision = p.get("sealed_revision")
        self._emergency = EmergencyVerdict(**{**p["emergency"], "new_this_turn": False}) if p.get("emergency") else EmergencyVerdict()
        self._hold = p.get("hold", False)
        self._check_danger = EmergencyVerdict(**p["check_danger"]) if p.get("check_danger") else None
        self._emergency_flag = p.get("emergency_flag", False)
        if self.legacy is not None:
            for k, (v, c, s) in p.get("legacy_slots", {}).items():
                self.flow_state.filled_slots[k] = SlotValue(v, c, s)
            self.flow_state.draft_revision = max(revision, 1)
            if p.get("case_id"):
                self.case.case_id = p["case_id"]

    def _save(self) -> None:
        if self.draft_id is None or self.lifecycle().state == "finalized":
            return
        try:
            self.store.save_revision(self.draft_id, self.revision, self._payload(), sealed=self.sealed)
        except Exception as exc:
            raise DraftSaveFailed(str(exc)) from exc

    @property
    def revision(self) -> int:
        return self.flow_state.draft_revision if self.legacy is not None else self._revision

    @property
    def sealed(self) -> bool:
        return self._sealed_revision is not None and self._sealed_revision == self.revision

    def lifecycle(self) -> Lifecycle:
        rec = self.store.get(self.call_id)
        return rec.lifecycle if rec else Lifecycle()

    # ---- consent ----

    def grant_consent(self, source: Literal["screen", "spoken"] = "spoken") -> Snapshot:
        if self.consent != "granted":
            self.consent = "granted"
            rec = self.store.get_or_create(self.call_id)
            if rec.payload:
                self._load(rec.draft_id, rec.revision, rec.payload)
            else:
                self.draft_id = rec.draft_id
                self._consent_source = source
                self._save()
        return self.snapshot()

    def answer_consent(self, text: str) -> Snapshot:
        """The emergency rules run first; a reported danger is never taken as only a consent answer."""
        self._new_emergency = False
        self._register(self.safety.check_deterministic(text))
        if self._hold:
            return self.snapshot()
        ans = consent_answer(text, self.locale_cfg["consent_words"])
        if ans is True:
            return self.grant_consent("spoken")
        if ans is False:
            return self.withdraw_consent()
        self.consent_tries += 1
        return self.snapshot()

    def withdraw_consent(self) -> Snapshot:
        """A refusal, at the start or mid-call, wipes the session and its draft."""
        self.store.delete_call(self.call_id)
        emergency, hold, check = self._emergency, self._hold, self._check_danger
        self._reset()
        self._emergency, self._hold, self._check_danger = emergency, hold, check  # safety state is never wiped
        self.consent = "refused"
        return self.snapshot()

    # ---- emergency ----

    def _register(self, v: SafetyVerdict) -> None:
        if v.triggered:
            self._emergency = EmergencyVerdict(
                True, v.priority, v.rule_code, v.emergency_number, v.guidance_id or f"guidance/{v.rule_code}",
                v.matched_keyword,
            )
            self._new_emergency = True
            self._hold = True
            self._check_danger = None
            self._emergency_flag = True
        elif v.suppressed and not self._hold:
            self._emergency = EmergencyVerdict(
                priority=v.priority, rule_code=v.rule_code, number=v.emergency_number, guidance_id=v.guidance_id,
                matched=v.matched_keyword, suppressed=v.suppressed,  # type: ignore[arg-type]
            )
            self._check_danger = self._emergency
        elif not self._hold and self._check_danger is None:
            self._emergency = EmergencyVerdict()

    def _answer_danger_check(self, text: str) -> None:
        if self._check_danger is None or self._hold:
            return
        words = self.locale_cfg.get("emergency_language") or {}
        if _has_phrase(text, words.get("danger_no", [])):
            self._check_danger = None
            self._emergency = EmergencyVerdict()
        elif _has_phrase(text, words.get("danger_yes", [])):
            c = self._check_danger
            self._register(SafetyVerdict(True, c.priority, c.rule_code, c.number, "", c.matched, c.guidance_id))

    async def evaluate_emergency(self, text: str) -> SafetyVerdict:
        pending = self._check_danger
        v = await self.safety.evaluate(text)
        self._register(v)
        if not v.triggered and pending is not None and v.suppressed is None:
            self._check_danger = pending
            self._answer_danger_check(text)
        return v

    def continue_after_emergency(self) -> Snapshot:
        """Only the caller can choose to continue the draft after emergency guidance (D026)."""
        self._hold = False
        self._check_danger = None
        self._emergency = EmergencyVerdict()
        self._save()
        return self.snapshot()

    # ---- turns ----

    async def apply(self, ev: TurnEvidence, *, expected_revision: int) -> Snapshot:
        async with self._lock:
            if expected_revision != self.revision:
                raise StaleRevision(f"reading for revision {expected_revision}, current is {self.revision}")
            self._new_emergency = False
            scrubbed = self.privacy.scrub(ev.text)
            kinds = list(scrubbed.redactions_applied)
            readings: dict[str, Any] = {}
            for k, v in ev.slot_readings.items():
                if isinstance(v, str):
                    v, hit = self.privacy.scrub_aadhaar(v)
                    if hit and "aadhaar" not in kinds:
                        kinds.append("aadhaar")
                readings[k] = v
            self._redactions = tuple(kinds)
            await self.evaluate_emergency(ev.text)
            if expected_revision != self.revision:  # re-check after the classifier await
                raise StaleRevision(f"revision moved to {self.revision} during the turn")
            if self.consent != "granted" or self.lifecycle().state == "finalized":
                return self.snapshot()  # nothing is recorded

            self._turns += 1
            frozen = self.sealed and not self._is_correction(scrubbed.redacted_text)
            before = {k: f.value for k, f in self._fields.items()}
            asked = self._next_goal()
            if self.legacy is None and not frozen:
                self._read(scrubbed.redacted_text, readings)
                self._take_bare_answer(asked, scrubbed.redacted_text)
                self._cap_reasks(asked, scrubbed.redacted_text)
            if {k: f.value for k, f in self._fields.items()} != before:
                self._revision += 1
            self._save()
            return self.snapshot()

    def _take_bare_answer(self, asked: Goal, text: str) -> None:
        """A bare reply to a free-text question fills that field when no reading did, so the call moves on."""
        if asked.kind != "ask_field" or not text.strip() or self._filled(asked.field or ""):
            return
        if asked.field in BARE_ANSWER_FIELDS:
            self._set(asked.field, text.strip(), "valid", "answer")
        elif asked.field in YES_NO_FIELDS:  # the same yes and no words as call consent
            ans = consent_answer(text, self.locale_cfg["consent_words"])
            if ans is not None:
                self._set(asked.field, "yes" if ans else "no", "valid", "answer")

    def _cap_reasks(self, asked: Goal, text: str) -> None:
        """A detail question is asked at most twice. On the second unclear reply the caller's own words are kept
        as a tentative answer (a yes-or-no field is taken as no), so the call moves on instead of looping.
        The issue and the place are never skipped: routing needs them."""
        field = asked.field or ""
        if asked.kind != "ask_field" or field in ("issue", "location") or self._filled(field):
            self._unanswered.pop(field, None)
            return
        self._unanswered[field] = self._unanswered.get(field, 0) + 1
        if self._unanswered[field] >= 2:
            value = "no" if field in YES_NO_FIELDS else (text.strip() or "not given")
            self._set(field, value, "tentative", "reask_cap")

    def _is_correction(self, text: str) -> bool:
        """A correction verb or a negation from the locale data. It reopens a sealed draft only when the
        turn also changes a value; a bare one, or a repeat of the sealed value, changes nothing (D042)."""
        cfg = self.locale_cfg
        return _has_phrase(text, [*cfg.get("correction_verbs", []), *cfg.get("reopen_negations", [])])

    def _set(self, name: str, value: Any, status: FieldStatus, source: str, candidates: tuple = ()) -> None:
        if value is None or value == "":
            return
        self._fields[name] = FieldState(name, status, value, source, candidates)

    def _take_place(self, reading: Any, source: str) -> None:
        current = self._fields.get("location")
        if source == "router" and current and current.status == "valid" and self._precise and not reading.location_precise:
            return  # never replace a precise location with a vaguer mention
        self._place_candidates = reading.place_candidates
        if reading.place is not None:
            p = reading.place
            self._place = p
            self._precise = reading.location_precise
            self._set("location", reading.location_spoken or p.local_body, "valid" if self._precise else "tentative", source)
            self._set("district", p.district, "valid", source)
            self._set("local_body", p.local_body, "valid", source)
        elif reading.location_spoken:
            self._set("location", reading.location_spoken, "ambiguous", source)
        if reading.location_spoken:
            self._set("location_spoken", reading.location_spoken, "valid" if reading.place else "ambiguous", source)

    def _read(self, text: str, readings: dict[str, Any]) -> None:
        if text.strip():
            r = self.plugin.read(text)
            if r.intent:
                if "issue" not in self._fields:
                    self._set("issue_detail", text, "tentative", "voice")
                self._set("issue", r.intent, "valid", "router", r.intent_candidates)
            if r.road_class != "local":
                self._road_class = r.road_class
            if r.place is not None or ("location" not in self._fields and r.location_spoken):
                self._take_place(r, "router")
        for name, value in readings.items():
            if name == "issue":
                r = self.plugin.read(str(value))
                if r.intent:
                    self._set("issue", r.intent, "valid", "reading", r.intent_candidates)
                    if "issue_detail" not in self._fields and text.strip():  # the caller's own words describe it
                        self._set("issue_detail", text.strip(), "tentative", "voice")
                else:  # no maintained schema: keep the caller's words and send it to general review
                    self._set("issue", GENERAL_REVIEW, "tentative", "reading")
                    self._set("issue_detail", str(value), "tentative", "reading")
            elif name == "location":
                r = self.plugin.read(str(value))
                self._take_place(r, "reading")
                if r.place is not None:
                    self._precise = True  # a location the caller gave in their own words
                    self._set("location", str(value), "valid", "reading")
            else:
                self._set(name, value, "valid", "reading")

    # ---- confirmation ----

    def confirm(self, revision: int, source: Literal["screen", "spoken"]) -> Snapshot:
        if revision != self.revision:
            raise StaleRevision(f"confirmation for revision {revision}, current is {self.revision}")
        if self.sealed:
            return self.snapshot()
        if self.consent != "granted" or self._next_goal().kind != "confirm":
            raise NotReady(f"next goal is {self._next_goal()}")
        led = self._ledger.setdefault(revision, _Ledger())
        before = (led.spoken, led.screen, self._sealed_revision)
        if source == "screen":
            led.screen = 1  # at most one screen confirmation counts per revision
        else:
            led.spoken += 1
        if led.spoken + led.screen >= 2 and led.spoken >= 1:
            self._sealed_revision = revision
        try:
            self._save()  # the seal exists only once it is stored
        except DraftSaveFailed:
            led.spoken, led.screen, self._sealed_revision = before
            raise
        finally:
            self._mirror_legacy()
        return self.snapshot()

    def reset_confirmations(self) -> None:
        """The caller disputed the read-back: confirmations for this revision start over."""
        self._ledger.pop(self.revision, None)
        self._mirror_legacy()

    def _mirror_legacy(self) -> None:
        if self.legacy is None:
            return
        led = self._ledger.get(self.revision, _Ledger())
        self.flow_state.confirmation_count = led.spoken + led.screen
        self.flow_state.confirmed_revision = self.revision if (led.spoken + led.screen) else None

    # ---- legacy flow (ported orchestrator) ----

    def patch(self, updates: dict[str, tuple[Any, float]], source: str = "voice") -> dict[str, list[str]]:
        assert self.legacy is not None, "patch() serves the legacy flow only"
        clean = {k: ((self.privacy.scrub_aadhaar(v)[0] if isinstance(v, str) else v), c) for k, (v, c) in updates.items()}
        diff = self.legacy.flow.apply_slot_patch(self.flow_state, clean, source=source)
        self._mirror_legacy()  # the ledger is keyed by revision, so a bumped revision starts unconfirmed
        self._save()
        return diff

    def save(self) -> None:
        self._save()

    # ---- goals ----

    def _filled(self, name: str) -> bool:
        if name == "location":
            return self._place is not None
        return name in self._fields

    def _asks(self, intent: str) -> list[dict[str, Any]]:
        return list(GENERAL_ASKS) if intent == GENERAL_REVIEW else self.plugin.asks(intent)

    def _confirm_goal(self) -> Goal:
        """Half-confirmed: ask only for what is still missing, never the whole read-back again."""
        led = self._ledger.get(self.revision)
        if led is None or not (led.spoken or led.screen):
            return goal("confirm")
        return Goal("confirm", None, "template", "confirm.again" if led.spoken else "confirm.after_screen")

    def _next_goal(self) -> Goal:
        if self.legacy is None and self._hold:
            return goal("emergency_hold")
        if self.legacy is None and self._check_danger is not None:
            return goal("check_danger")
        if self.consent == "refused":
            return Goal("closing", None, "template", "consent.refused")
        if self.consent != "granted":
            return goal("consent") if self.consent_tries == 0 else Goal("consent", None, "template", "consent.reask")
        if self.sealed:
            return goal("closing")
        if self.legacy is not None:
            g, _, _ = self.legacy.flow.compute_next_goal(self.flow_state)
            if g == "confirm_draft":
                return self._confirm_goal()
            return goal("closing") if g == "seal_draft" else goal("ask_field", g)
        intent = self._fields.get("issue")
        if intent is None:
            return goal("ask_field", "issue")
        if self._place is None:
            return goal("disambiguate" if "location" in self._fields else "ask_field", "location")
        contracts = set(self._routing().contracts)
        asks = self._asks(intent.value)

        def required(a: dict[str, Any]) -> bool:
            return "*" in a["required_for"] or bool(contracts & set(a["required_for"]))

        for a in asks:
            if a["identifier"] and required(a) and not self._filled(a["slot"]):
                return goal("ask_field", a["slot"])
        has_identifier = any(a["identifier"] and required(a) for a in asks)
        if not self._precise and not has_identifier and not self._filled("location_landmark"):
            return goal("ask_field", "location_landmark")
        for a in asks:
            if required(a) and not self._filled(a["slot"]):
                return goal("ask_field", a["slot"])
        return self._confirm_goal()

    def _routing(self) -> RoutingResult:
        intent = self._fields.get("issue")
        if intent is not None and intent.value == GENERAL_REVIEW:
            return RoutingResult(status="review", intent=GENERAL_REVIEW, local_body=self._place and self._place.local_body,
                                 level=self._place and self._place.level, reason="no maintained complaint schema")
        return self.plugin.route_for(intent.value if intent else None, self._place, self._road_class)

    # ---- speech data ----

    def _labels(self, key: str, value: Any) -> dict[str, str]:
        lab = prompts()["labels"]
        if key == "issue":
            return dict(lab["intents"].get(str(value), {}))
        if key == "district":
            ta = lab["districts"].get(str(value))
            return {"ta": ta, "en": str(value)} if ta else {"en": str(value)}
        if key == "local_body" and self._place is not None:
            p = self._place
            dist_ta = lab["districts"].get(p.district or "")
            area = lab["area_types"].get(p.area_type or "district", {})
            if not dist_ta or not area:
                return {"en": str(value)}
            if p.area_type in (None, "gcc", "town_panchayat", "village_panchayat") or str(value).startswith(p.district or "\0"):
                ta = f"{dist_ta} {area['ta']}"
            else:  # a town named apart from its district: say the district and the body's type
                ta = f"{dist_ta} மாவட்டத்தில் உள்ள {area['ta']}"
            return {"ta": ta, "en": str(value)}
        return {}

    def fallback_prompt(self, goal_: Goal, language: str | None = None) -> str:
        """The scripted prompt for a goal, from data: exact speech, and Layer 2's fallback (D037, D043)."""
        lang = language or self.language
        g = goal_ if goal_.template_id else goal(goal_.kind, goal_.field)
        tpl = prompts()["templates"][lang][g.template_id]
        facts = {f.key: f.labels for f in self.snapshot().speakable_facts}
        joiner = " அல்லது " if lang == "ta" else " or "
        numbers = re.findall(r"\d{3,4}", self._emergency.number or self._check_danger_number()) or ["112"]
        field_label = prompts()["labels"]["fields"].get(g.field or "", {}).get(lang, "")
        return tpl.format(
            numbers=joiner.join(numbers),
            field=field_label,
            issue=facts.get("issue", {}).get(lang, ""),
            local_body=facts.get("local_body", {}).get(lang, ""),
            reference=self.draft_id or "",
            place=self._landmark_phrase(lang),
        )

    def _landmark_phrase(self, lang: str) -> str:
        """The caller's nearby street or landmark for the read-back, as ", <words> அருகே" / " near <words>".
        The place itself is still named only by its official label; a Tamil prompt carries no Latin text."""
        f = self._fields.get("location_landmark")
        words = str(f.value).strip(" .,") if f is not None and f.value else ""
        if not words or (lang == "ta" and re.search(r"[A-Za-z]", words)):
            return ""
        return f", {words} அருகே" if lang == "ta" else f" near {words}"

    def _check_danger_number(self) -> str:
        return self._check_danger.number if self._check_danger else ""

    # ---- snapshot ----

    def snapshot(self) -> Snapshot:
        g = self._next_goal()
        sealed = self.sealed
        fields: dict[str, FieldState] = {}
        names: list[str] = list(BASE_FIELDS)
        intent = self._fields.get("issue")
        if intent is not None and self.legacy is None:
            names += [a["slot"] for a in self._asks(intent.value) if a["slot"] not in names]
        names += [k for k in self._fields if k not in names]
        current = dict(self._fields)
        if self.legacy is not None:
            current.update({k: FieldState(k, "valid", v.value, v.source) for k, v in self.flow_state.filled_slots.items()})
            names += [k for k in self.flow_state.filled_slots if k not in names]
        for n in names:
            f = current.get(n) or FieldState(n, "missing")
            if sealed and f.status != "missing":
                f = replace(f, status="confirmed")
            fields[n] = f
        routing = self._routing() if self.legacy is None else RoutingResult()
        facts = [
            Fact(k, f.value, f.source or "", self._labels(k, f.value), k in GROUNDING_FIELDS)
            for k, f in fields.items()
            if f.status in ("valid", "confirmed") and k not in PII_FIELDS and AADHAAR_MARK not in str(f.value)
        ]
        if routing.status == "resolved":
            facts.append(Fact("route.department", routing.department, "routing", {"en": str(routing.department)}, True))
        led = self._ledger.get(self.revision, _Ledger())
        return Snapshot(
            call_id=self.call_id,
            draft_id=self.draft_id,
            revision=self.revision,
            consent=self.consent,
            fields=fields,
            next_goal=g,
            place_candidates=tuple(
                PlaceCandidate(p.district, p.local_body, p.level, p.area_type, p.score, p.source,
                               p.lgd_code, p.lgd_name)
                for p in self._place_candidates
            ),
            speakable_facts=tuple(facts),
            routing=routing,
            emergency=replace(self._emergency, new_this_turn=self._new_emergency and self._emergency.triggered),
            confirmation=Confirmation(self.revision, led.spoken, led.screen, sealed),
            lifecycle=self.lifecycle(),
            redactions=self._redactions,
            turn_id=self.turn_id,
            agent_version=self.agent_version,
            language=self.language,
            versions=self.versions,
        )
