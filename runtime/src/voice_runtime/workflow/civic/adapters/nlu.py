"""Multilingual NLU, Conservative Phonetic Repair & Dual-Script Entity Graph Adapter.

Iteration 5 Fixes (E1, E7, L9, L22, L23, L24, L26, L27, L32, L39, L41, L43, L44):
- E1/L22: Generic nouns removed from jurisdiction aliases; district named in utterance
  outranks any alias; CMWSSB strictly inside Chennai; sewage outranks water_supply.
- L9/L23: Never paste gazetteer streets ("Vth Ave", "100 Feet Road") into location_address;
  keep the citizen's own place words while setting ward/zone in their own slots.
- L24/L32: Place answers, corrections, protests, and filler never overwrite issue_description.
- L26/E7: Durations accept digits ("2 நாளா", "3 நாள் ஆச்சு"), "நேத்துலேருந்து", "மூணு நாளாச்சு";
  phone-digit utterances never fill duration.
- L41: No category without an actual stated problem (bare "road" is not road_damage).
- L43/L27: Reject non-Tamil/non-Latin Indic scripts (Gujarati, Devanagari, etc.).
- L44: Detect pure-English callers so the orchestrator mirrors English (C45).
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Set, Tuple

from voice_runtime.workflow.civic.core.contracts import (
    EntityCandidate,
    EntityResolution,
    EntityResolverAdapter,
    TranscriptEvent,
)
from voice_runtime.workflow.civic.core.privacy_firewall import PrivacyFirewall
from voice_runtime.workflow.civic.core.statewide_resolver import StatewideJurisdictionResolver
from voice_runtime.workflow.civic.core.tamil_numbers_dates import (
    REPAIR_DENYLIST,
    parse_relative_date_ist,
    parse_tamil_ordinals,
)

_YES_NO_STOP_TOKENS: Set[str] = {
    "aama", "aamam", "aamanga", "seri", "sari", "seringa", "uruthi", "urudhi", "confirm", "confirmed",
    "yes", "no", "ok", "okay", "illa", "illai", "vendam", "vendaam", "stop", "wait",
    "ஆமா", "ஆமாம்", "ஆமாங்க", "சரி", "சரிங்க", "உறுதி", "முறுதி", "முருதி", "உருதி",
    "இல்ல", "இல்லை", "வேண்டாம்", "வேணாம்", "நிறுத்து", "நிறுத்துங்க", "பண்ணுங்க", "ம்ம்", "hmm",
}

_PROTEST_CORRECTION_RE = re.compile(
    r"(?:தப்பு|தப்பா|சொல்லவே\s*இல்ல|இல்ல\s*,|இல்ல\s+இல்ல|நிறுத்து|நிறுத்துங்க|wrong|mistake|place\s+தப்பு|இடம்\s+தப்பு|மாத்துங்க)",
    re.IGNORECASE,
)

_DURATION_RE = re.compile(
    r"(\b\d+\s*(?:days?|weeks?|months?|naal|naala|நாள்|நாளாய்|நாளாக|நாளா|நாளாச்சு|நாட்கள்)(?![A-Za-z0-9_\u0B80-\u0BFF])"
    r"|(?:rendu|moonu|naalu|anju|oru|ரெண்டு|மூணு|மூன்று|நாலு|நான்கு|ஒரு)\s*(?:naal|naala|naalachu|நாள்|நாளாய்|நாளாக|நாளா|நாளாச்சு|நாட்கள்|வாரம்)"
    r"|நேத்துலேருந்து|நேற்றுலேருந்து|நேத்து\s*இருந்து|நேற்று\s*இருந்து|since\s+yesterday|yesterday)",
    re.IGNORECASE,
)

# Non-Tamil Indic scripts (Devanagari, Bengali, Gurmukhi, Gujarati, Oriya, Telugu, Kannada, Malayalam)
_OTHER_SCRIPT_RE = re.compile(r"[\u0900-\u0B7F\u0C00-\u0D7F]")
_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_TANGLISH_CUES = {
    "la", "kitta", "pakkathula", "pakkam", "eriyala", "naala", "saakkadai", "kuppai",
    "pallam", "aama", "seri", "illa", "urudhi", "uruthi", "thanni", "kudineer",
    "nandri", "en", "number", "onbathu", "ettu", "naalu", "rendu", "moonu", "vizhunthu", "kidakku",
    # v6: common Tanglish verbs/fillers; without them "mosquito romba irukku, drainage clean pannala" read as English
    "romba", "irukku", "iruku", "irukkudhu", "pannala", "pannunga", "panna", "aachu", "achu", "illai", "vandhu",
    "varala", "edukkala", "keela", "mela", "enga", "unga", "naal", "vizhunthuduchu", "odanju", "kuzhi", "thollai",
}


def _strip_edge_punct(text: str) -> str:
    return re.sub(r"^[^\w\u0B80-\u0BFF]+|[^\w\u0B80-\u0BFF]+$", "", (text or "").strip().lower())


def _detect_caller_language(text: str) -> str:
    if _TAMIL_RE.search(text or ""):
        return "ta"
    words = [w.lower() for w in re.findall(r"[A-Za-z]+", text or "")]
    if len(words) >= 4 and not any(w in _TANGLISH_CUES for w in words):
        return "en"
    return "ta"


def _extract_citizen_place_phrase(text: str, sw: Any) -> Optional[str]:
    """Extracts the citizen's own place words without pasting gazetteer streets (L9, L23, L24)."""
    clean = re.sub(r"^(?:அதான்\s+சொல்லுவோம்ல|நான்\s+வந்து|இங்க)\s*", "", (text or "").strip())

    # 1. Explicit vicinity phrase ("Madurai Periyar bus stand kitta...", "Adyar signal kitta...", "Tower Park back side-la...")
    m_vic = re.search(
        r"([A-Za-z0-9\u0B80-\u0BFF .'-]+?)(?:\s*-\s*la\b|\s+(?:pakkathula|பக்கத்துல|kitta|கிட்ட|arugil|எதிரில்|opposite-la|pakkam)\b)",
        clean,
        re.IGNORECASE,
    )
    if m_vic:
        cand = m_vic.group(1).strip(" ,.-")
        # Trim trailing issue words if accidentally included
        cand = re.sub(r"\s+(?:streetlight|light|saakkadai|kuppai|water|pipe|pothole|pallam).*$", "", cand, flags=re.IGNORECASE).strip()
        if cand and len(cand) >= 3 and _strip_edge_punct(cand) not in _YES_NO_STOP_TOKENS:
            return cand

    # 2. English preposition ("near Adyar signal", "at Tower Park")
    m_en = re.search(r"\b(?:near|at|in|on)\s+([A-Za-z0-9\u0B80-\u0BFF .'-]{3,50})", clean, re.IGNORECASE)
    if m_en:
        cand = m_en.group(1).strip(" ,.!?")
        cand = re.sub(r"\s+(?:for|since|from)\s+.*$", "", cand, flags=re.IGNORECASE).strip()
        if cand and _strip_edge_punct(cand) not in _YES_NO_STOP_TOKENS and cand.lower() not in {"the crossing", "crossing", "the road"}:
            return cand

    # 3. Short place-only reply (e.g. "பாளையங்கோட்டை, திருநெல்வேலி" or "Vijayanagar bus stand" or "காந்திபுரத்துல")
    if sw and sw.resolved:
        # Keep the full locality + district if citizen gave both (e.g. "பாளையங்கோட்டை, திருநெல்வேலி")
        if len(clean.split()) <= 6 and not _PROTEST_CORRECTION_RE.search(clean):
            # Strip trailing issue clauses if present
            stripped = re.split(r"\b(?:saakkadai|sewage|overflow|streetlight|kuppai|water|pipe|pothole|pallam|சாக்கடை|தெருவிளக்கு|குப்பை|தண்ணி)\b", clean, maxsplit=1, flags=re.IGNORECASE)[0].strip(" ,.-")
            if stripped and len(stripped) >= 3:
                return stripped
        # Fallback to landmark's short primary name (before '·' street suffix) or district name
        if sw.landmark_name:
            return str(sw.landmark_name).split("·")[0].strip()
        if sw.district_name:
            return str(sw.district_name)
    return None


class LocalEntityGraphNLU(EntityResolverAdapter):
    def __init__(
        self,
        vocab_pack: Dict[str, Any],
        locale_cfg: Dict[str, Any],
        disambiguation_margin: float = 0.12,
    ) -> None:
        self.locale_cfg = locale_cfg
        self.disambiguation_margin = disambiguation_margin
        self.privacy = PrivacyFirewall(locale_cfg)
        self.statewide = StatewideJurisdictionResolver()
        self.vocab_pack: Dict[str, Any] = {}
        self.hard_denylist: Set[str] = set()
        self.hot_reload_vocab(vocab_pack)

    def hot_reload_vocab(self, vocab_pack: Dict[str, Any]) -> None:
        self.vocab_pack = vocab_pack
        self.hard_denylist = {w.strip().lower() for w in vocab_pack.get("hard_denylist", [])} | REPAIR_DENYLIST

    def apply_phonetic_repairs(self, text: str, active_slot: Optional[str], conf: float) -> Tuple[str, List[str]]:
        repaired = text
        applied: List[str] = []
        for rule in self.vocab_pack.get("phonetic_repairs", []):
            wrong = str(rule.get("wrong", "")).strip()
            right = str(rule.get("right", "")).strip()
            scope = rule.get("slot_scope")
            floor = float(rule.get("confidence_floor", 0.55))
            if not wrong or not right:
                continue
            if wrong.lower() in self.hard_denylist or right.lower() in self.hard_denylist:
                continue
            if scope and active_slot and scope != active_slot:
                continue
            if conf < floor:
                continue
            pattern = re.compile(
                rf"(?<![A-Za-z0-9_\u0B80-\u0BFF]){re.escape(wrong)}(?![A-Za-z0-9_\u0B80-\u0BFF])",
                re.IGNORECASE,
            )
            if pattern.search(repaired):
                repaired = pattern.sub(right, repaired)
                applied.append(f"{wrong}->{right}")
        return repaired, applied

    def _stem_agglutinative(self, text_lower: str) -> str:
        suffixes = sorted(self.vocab_pack.get("agglutinative_suffixes", []), key=len, reverse=True)
        if not suffixes:
            return text_lower
        out_tokens = []
        for tok in text_lower.split():
            clean = re.sub(r"[^\w\u0B80-\u0BFF]", "", tok)
            stemmed = clean
            for suf in suffixes:
                if len(clean) > len(suf) + 2 and clean.endswith(suf):
                    stemmed = clean[: -len(suf)]
                    break
            out_tokens.append(stemmed)
        return " ".join(out_tokens)

    @staticmethod
    def _sound_key(text: str) -> str:
        """Tamil sound-alike fold (location research step 4): ழ/ள→ல, ண/ந→ன, ற→ர, joined words.

        Sarvam writes the same spoken word several ways ("தெருவிளக்கு", "தெருவிழக்கு", "தெருவிலக்கு"); the fold makes
        them one key. Used only as a fallback after exact matching, at a lower score."""
        return (text.translate(str.maketrans({"ழ": "ல", "ள": "ல", "ண": "ன", "ந": "ன", "ற": "ர"}))
                .replace(" ", ""))

    def _score_aliases(self, text_lower: str, entries: List[Dict[str, Any]], entity_type: str) -> List[EntityCandidate]:
        scored: List[EntityCandidate] = []
        stemmed_text = self._stem_agglutinative(text_lower)
        folded_text = self._sound_key(text_lower)
        for entry in entries:
            best_score = 0.0
            best_alias = ""
            for alias in entry.get("aliases", []):
                al = alias.lower()
                pat = rf"(?<![A-Za-z0-9_\u0B80-\u0BFF]){re.escape(al)}(?![A-Za-z0-9_\u0B80-\u0BFF])"
                if re.search(pat, text_lower) or re.search(pat, stemmed_text):
                    score = 0.96 if len(al) >= 5 else 0.88
                elif len(al) >= 5 and al in text_lower:
                    score = 0.86
                elif len(al) >= 5 and re.search(r"[஀-௿]", al) and self._sound_key(al) in folded_text:
                    score = 0.84  # same word, different Tamil spelling of ழ/ள/ல, ண/ன/ந or ற/ர
                else:
                    score = SequenceMatcher(None, al, text_lower).ratio() * 0.75
                if score > best_score:
                    best_score = score
                    best_alias = alias
            if best_score >= 0.65:
                scored.append(
                    EntityCandidate(
                        entity_type=entity_type,
                        entity_id=entry["id"],
                        canonical=entry["canonical"],
                        score=round(best_score, 3),
                        matched_alias=best_alias,
                    )
                )
        scored.sort(key=lambda c: c.score, reverse=True)
        return scored

    def resolve(self, transcript: TranscriptEvent, active_slot: Optional[str] = None) -> EntityResolution:
        raw = transcript.asr_final or transcript.asr_raw or ""
        # L43: Reject non-Tamil/non-Latin Indic scripts (Gujarati, Devanagari, etc.)
        if _OTHER_SCRIPT_RE.search(raw):
            return EntityResolution(
                normalized=raw,
                candidates=(),
                validated_slots={},
                provenance={"asr_raw": raw, "asr_final": raw, "other_script_rejected": True, "caller_language": "ta"},
                needs_disambiguation=False,
                unsupported_jurisdiction=False,
            )

        normalized, repairs_applied = self.apply_phonetic_repairs(raw, active_slot, transcript.conf)
        normalized_ord = parse_tamil_ordinals(normalized)
        lowered = normalized_ord.lower()
        is_yes_no_utterance = _strip_edge_punct(normalized) in _YES_NO_STOP_TOKENS
        is_protest = bool(_PROTEST_CORRECTION_RE.search(normalized))
        caller_lang = _detect_caller_language(normalized)

        aliases_cfg = self.vocab_pack.get("entity_aliases", {})
        jur_candidates = self._score_aliases(lowered, aliases_cfg.get("jurisdictions", []), "jurisdiction")
        cat_candidates = self._score_aliases(lowered, aliases_cfg.get("categories", []), "category")

        # L22: Sewage / drainage on road MUST outrank water_supply ("சாக்கடை தண்ணி" -> drainage_sewage!)
        if any(tok in lowered for tok in ("சாக்கடை", "saakkadai", "sakadai", "drainage", "sewage")):
            cat_candidates = [
                EntityCandidate("category", "drainage_sewage", "drainage_sewage", 0.99, "sewage_priority")
            ] + [c for c in cat_candidates if c.canonical != "drainage_sewage"]

        all_candidates = jur_candidates + cat_candidates
        validated_slots: Dict[str, Any] = {}
        needs_disambiguation = False
        unsupported_jurisdiction = False

        if any(tok in lowered for tok in ("outside district", "another state", "unsupported zone", "out of city")):
            unsupported_jurisdiction = True

        # Phone extraction FIRST so digits-only phone utterances never pollute duration (E7!)
        is_phone_utterance = False
        if not is_yes_no_utterance:
            scrubbed = self.privacy.scrub(normalized)
            if scrubbed.extracted_digits_for_slot and len(scrubbed.extracted_digits_for_slot) == 10:
                validated_slots["contact_phone"] = scrubbed.extracted_digits_for_slot
                is_phone_utterance = not cat_candidates and not jur_candidates

        if cat_candidates and not is_phone_utterance:
            validated_slots["category"] = cat_candidates[0].canonical

        # L26 & E7: Duration extraction (skip if this is a phone-number utterance!)
        if not is_phone_utterance and not is_yes_no_utterance:
            dur_m = _DURATION_RE.search(normalized)
            if dur_m:
                validated_slots["duration"] = dur_m.group(1).strip()

        if is_protest and not cat_candidates:
            return EntityResolution(normalized=normalized, candidates=(), validated_slots={}, provenance={'asr_raw': raw, 'asr_final': raw, 'is_protest': True, 'caller_language': caller_lang})

        # E1 & D3: Statewide + Ward-Level resolver runs BEFORE Chennai-only vocab_pack jurisdictions
        sw = self.statewide.resolve(normalized_ord, category=validated_slots.get("category"))

        if sw.ambiguous_area and not unsupported_jurisdiction and not is_phone_utterance:
            needs_disambiguation = True
        elif sw.resolved and sw.district_name and sw.district_name != "Chennai" and not unsupported_jurisdiction and not is_phone_utterance:
            # E1/L22: Non-Chennai district named in utterance ALWAYS outranks Chennai vocab_pack aliases!
            validated_slots["district"] = sw.district_name
            validated_slots["jurisdiction"] = sw.local_body
            if sw.ward:
                validated_slots["ward"] = sw.ward
            if sw.zone:
                validated_slots["zone"] = sw.zone
            if sw.default_channel:
                validated_slots["fallback_channel"] = sw.default_channel
            if sw.department and "category" in validated_slots:
                validated_slots["target_agency"] = sw.department
            place_phrase = _extract_citizen_place_phrase(normalized, sw)
            if place_phrase:
                validated_slots["location_address"] = place_phrase
        elif sw.resolved and sw.ward and not unsupported_jurisdiction and not is_phone_utterance:
            # Verified Chennai ward landmark (keep citizen's own place words, NEVER paste gazetteer Ave/Road!)
            validated_slots["ward"] = sw.ward
            if sw.zone:
                validated_slots["zone"] = sw.zone
            if sw.district_name:
                validated_slots["district"] = sw.district_name
            validated_slots["fallback_channel"] = "gcc_pgrs"
            place_phrase = _extract_citizen_place_phrase(normalized, sw)
            if place_phrase:
                validated_slots["location_address"] = place_phrase
            if jur_candidates:
                validated_slots["jurisdiction"] = jur_candidates[0].canonical
            elif sw.local_body:
                validated_slots["jurisdiction"] = sw.local_body
        elif len(jur_candidates) >= 2 and (jur_candidates[0].score - jur_candidates[1].score) < self.disambiguation_margin:
            needs_disambiguation = True
        elif jur_candidates and not unsupported_jurisdiction and not is_phone_utterance:
            validated_slots["jurisdiction"] = jur_candidates[0].canonical
            validated_slots["district"] = "Chennai"
            validated_slots["fallback_channel"] = "gcc_pgrs"
            place_phrase = _extract_citizen_place_phrase(normalized, sw)
            if place_phrase:
                validated_slots["location_address"] = place_phrase
        elif sw.resolved and sw.local_body and not unsupported_jurisdiction and not is_phone_utterance:
            validated_slots["jurisdiction"] = sw.local_body
            if sw.district_name:
                validated_slots["district"] = sw.district_name
            if sw.default_channel:
                validated_slots["fallback_channel"] = sw.default_channel
            if sw.department and "category" in validated_slots:
                validated_slots["target_agency"] = sw.department
            place_phrase = _extract_citizen_place_phrase(normalized, sw)
            if place_phrase:
                validated_slots["location_address"] = place_phrase

        # Map target_agency from vocab_pack ONLY for Chennai jurisdictions
        if (
            "jurisdiction" in validated_slots
            and "category" in validated_slots
            and "target_agency" not in validated_slots
            and validated_slots.get("district", "Chennai") == "Chennai"
        ):
            for j in aliases_cfg.get("jurisdictions", []):
                if j["canonical"] == validated_slots["jurisdiction"]:
                    agency = j.get("agency_map", {}).get(validated_slots["category"])
                    if agency:
                        validated_slots["target_agency"] = agency
                    break
        if "jurisdiction" in validated_slots and "category" in validated_slots and "target_agency" not in validated_slots:
            if sw.resolved and sw.department:
                validated_slots["target_agency"] = sw.department

        # Name extraction (D5: strictly block yes/no/phone/protest)
        if not is_yes_no_utterance and not is_phone_utterance and not is_protest:
            name_m = re.search(r"(?:[Mm]y name is|[Ii] am|[Tt]his is)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", normalized)
            if name_m and _strip_edge_punct(name_m.group(1)) not in _YES_NO_STOP_TOKENS:
                validated_slots["caller_name"] = name_m.group(1).strip()
            elif (
                active_slot == "caller_name"
                and 1 <= len(normalized.split()) <= 3
                and not any(c.isdigit() for c in normalized)
                and not all(_strip_edge_punct(w) in _YES_NO_STOP_TOKENS for w in normalized.split())
            ):
                validated_slots["caller_name"] = normalized.strip().title()

        # Fallback location extraction when not matched by statewide resolver
        if (
            not is_yes_no_utterance
            and not is_phone_utterance
            and not is_protest
            and "location_address" not in validated_slots
            and not needs_disambiguation
        ):
            place_phrase = _extract_citizen_place_phrase(normalized, None)
            if place_phrase:
                validated_slots["location_address"] = place_phrase
            elif active_slot == "location_address" and len(normalized.strip()) >= 4:
                validated_slots["location_address"] = normalized.strip()

        # L32: Only set issue_description from actual complaint utterances — NEVER from place-only answers, corrections, or phone numbers!
        if not is_yes_no_utterance and not is_phone_utterance and not is_protest:
            if active_slot == "issue_description" and len(normalized.strip()) >= 8:
                validated_slots["issue_description"] = normalized.strip()
            elif "category" in validated_slots and len(normalized.split()) >= 3:
                validated_slots["issue_description"] = normalized.strip()

        rel_date, part_of_day = parse_relative_date_ist(normalized)
        provenance = {
            "asr_raw": transcript.asr_raw,
            "asr_final": transcript.asr_final,
            "normalized_text": normalized,
            "repairs_applied": repairs_applied,
            "resolved_relative_date": rel_date,
            "part_of_day": part_of_day,
            "ambiguous_area": sw.ambiguous_area,
            "disambiguation_prompt_ta": sw.disambiguation_prompt_ta,
            "disambiguation_prompt_en": sw.disambiguation_prompt_en,
            "caller_language": caller_lang,
            "is_protest": is_protest,
            "other_script_rejected": False,
            "vocab_pack_version": self.vocab_pack.get("version", "1.0.0"),
        }
        return EntityResolution(
            normalized=normalized,
            candidates=tuple(all_candidates),
            validated_slots=validated_slots,
            provenance=provenance,
            needs_disambiguation=needs_disambiguation,
            unsupported_jurisdiction=unsupported_jurisdiction,
        )
