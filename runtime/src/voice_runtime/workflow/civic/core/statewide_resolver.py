"""Statewide 38-District Tamil Nadu + Ward-Level Chennai Jurisdiction Resolver with Explicit Abstention (C67-C68, H6).

Resolves location utterances (Tamil Unicode, Tanglish, dialects, landmarks) to:
  district -> zone -> ward (when verified) -> local_body_type -> local_body -> department -> default_channel
- Fails closed (abstained=True) if any data file is missing (Rule H6: never crash on missing data).
- Resolves verified Chennai/Madurai/Coimbatore landmarks to exact wards (e.g., Tower Park -> Ward 103,
  Anna Arch -> Ward 102, Vijayanagar Bus Stand -> Ward 178, Phoenix Marketcity -> Ward 175).
- Detects ambiguous multi-ward areas (e.g. bare 'Velachery' or 'Anna Nagar') and returns a bilingual
  disambiguation prompt instead of guessing a ward (C67 <= 2.0% confidently wrong ward).
- Abstains on ward (ward=None) for corridors/cities without verified ward polygons (Navalur, Tirunelveli,
  Sholinganallur, Tambaram, Adyar).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent / "assets"


@dataclass(frozen=True)
class StatewideResolution:
    resolved: bool
    abstained: bool
    reason: str
    district_code: str | None = None
    district_name: str | None = None
    local_body_type: str | None = None
    local_body: str | None = None
    zone: str | None = None
    ward: str | None = None
    road_id: str | None = None
    landmark_name: str | None = None
    department: str | None = None
    default_channel: str | None = None
    ambiguous_area: str | None = None
    disambiguation_prompt_ta: str | None = None
    disambiguation_prompt_en: str | None = None
    confidence: float = 0.0


def _load_json_safe(path: Path) -> dict[str, Any] | None:
    """Fail-closed JSON loader (Rule H6): returns None if file is missing or unreadable."""
    try:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


class StatewideJurisdictionResolver:
    def __init__(
        self,
        geo_path: Path | None = None,
        taxonomy_path: Path | None = None,
        wards_path: Path | None = None,
    ) -> None:
        gp = geo_path or (ROOT / "data/geo/tn_38_districts.json")
        tp = taxonomy_path or (ROOT / "data/taxonomy/issue_department.json")
        wp = wards_path or (ROOT / "data/geo/tn_chennai_wards_landmarks.json")

        self.geo = _load_json_safe(gp) or {}
        self.taxonomy = _load_json_safe(tp) or {}
        self.wards_pack = _load_json_safe(wp) or {}
        self.data_available = bool(self.geo.get("districts"))
        self.districts: list[dict[str, Any]] = self.geo.get("districts", [])
        self.landmarks: list[dict[str, Any]] = self.wards_pack.get("landmarks", [])
        self.ambiguous_areas: dict[str, Any] = self.wards_pack.get("ambiguous_areas", {})

    def _match_landmark(self, raw_lower: str) -> tuple[float, dict[str, Any]] | None:
        best_score = 0.0
        best_lm: dict[str, Any] | None = None
        for lm in self.landmarks:
            for alias in lm.get("aliases", []):
                al = alias.lower().strip()
                if not al:
                    continue
                if al in raw_lower:
                    score = 0.96 if len(al) >= 6 else 0.90
                else:
                    # Fuzzy match for minor ASR typos like "Twer Park" -> "tower park"
                    words = re.findall(r"[a-z0-9\u0B80-\u0BFF]+", raw_lower)
                    al_words = al.split()
                    n = len(al_words)
                    score = 0.0
                    if n >= 1 and len(words) >= n:
                        for i in range(len(words) - n + 1):
                            window = " ".join(words[i : i + n])
                            ratio = SequenceMatcher(None, al, window).ratio()
                            if ratio >= 0.84:
                                score = max(score, ratio * 0.95)
                if score > best_score:
                    best_score = score
                    best_lm = lm
        # Tamil script aliases for key Chennai landmarks
        tamil_landmark_map = {
            "டவர் பார்க்": "Ward 103",
            "அண்ணா ஆர்ச்": "Ward 102",
            "விஜயநகர்": "Ward 178",
            "பீனிக்ஸ்": "Ward 175",
            "குருவிக்காரன்": "Ward 44",
            "காந்திபுரம்": "Ward 32",
            "காந்திபுர": "Ward 32",
        }
        for tok, ward_id in tamil_landmark_map.items():
            if tok in raw_lower:
                for lm in self.landmarks:
                    if lm.get("ward") == ward_id:
                        return (0.97, lm)
        if best_lm and best_score >= 0.80:
            return (best_score, best_lm)
        return None

    def _check_ambiguous_area(self, raw_lower: str) -> tuple[str, dict[str, Any]] | None:
        for area_key, spec in self.ambiguous_areas.items():
            trig = spec.get("trigger_pattern", "")
            if trig and re.search(trig, raw_lower, re.IGNORECASE):
                specifics = spec.get("specific_tokens", [])
                if not any(re.search(sp, raw_lower, re.IGNORECASE) for sp in specifics):
                    return (area_key, spec)
        return None

    def _district_by_name(self, name: str) -> dict[str, Any] | None:
        nl = name.lower()
        for d in self.districts:
            if d.get("name", "").lower() == nl:
                return d
        return None

    def resolve(self, location_text: str, category: str | None = None) -> StatewideResolution:
        if not self.data_available:
            return StatewideResolution(resolved=False, abstained=True, reason="missing_geo_data_abstained")

        raw = (location_text or "").strip().lower()
        if not raw:
            return StatewideResolution(resolved=False, abstained=True, reason="empty_location")

        # 1. Check verified ward-level landmark first (e.g., Tower Park -> Ward 103, Phoenix -> Ward 175)
        lm_hit = self._match_landmark(raw)
        if lm_hit:
            score, lm = lm_hit
            dist = self._district_by_name(lm.get("district", "Chennai")) or {}
            lb_type = dist.get("local_body_type", "municipal_corporation")
            dept = None
            channel = "gcc_email_or_whatsapp" if lm.get("district") == "Chennai" else "cm_cell_email"
            if category:
                routing = self.taxonomy.get("local_body_routing", {}).get(lb_type, {}).get(category, {})
                dept = routing.get("department")
                cand_ch = routing.get("default_channel", channel)
                channel = "cm_cell_email" if (cand_ch == "gcc_pgrs" and dist.get("name") != "Chennai") else cand_ch
            return StatewideResolution(
                resolved=True,
                abstained=False,
                reason="matched_verified_ward_landmark",
                district_code=dist.get("code", "TN-CHE"),
                district_name=dist.get("name", lm.get("district")),
                local_body_type=lb_type,
                local_body=dist.get("local_body", "Greater Chennai Corporation"),
                zone=lm.get("zone"),
                ward=lm.get("ward"),
                road_id=lm.get("road_id"),
                landmark_name=lm.get("name"),
                department=dept or dist.get("local_body", "Greater Chennai Corporation"),
                default_channel=channel,
                confidence=round(score, 3),
            )

        # 2. Check ambiguous multi-ward areas (e.g. bare Velachery or bare Anna Nagar -> abstain on ward & ask!)
        amb = self._check_ambiguous_area(raw)
        if amb:
            area_key, spec = amb
            dist = self._district_by_name("Chennai") or {}
            return StatewideResolution(
                resolved=False,
                abstained=True,
                reason=f"ambiguous_multi_ward_area:{area_key}",
                district_code=dist.get("code", "TN-CHE"),
                district_name=dist.get("name", "Chennai"),
                local_body_type=dist.get("local_body_type", "municipal_corporation"),
                local_body=dist.get("local_body", "Greater Chennai Corporation"),
                ward=None,
                ambiguous_area=area_key,
                disambiguation_prompt_ta=spec.get("prompt_ta"),
                disambiguation_prompt_en=spec.get("prompt_en"),
                confidence=0.60,
            )

        # 3. District-level match across all 38 TN districts (ward stays None -> never fabricated!)
        matches: list[tuple[float, dict[str, Any]]] = []
        for dist in self.districts:
            best = 0.0
            for alias in dist.get("aliases", []):
                al = alias.lower()
                pattern = rf"(?<![A-Za-z0-9_\u0B80-\u0BFF]){re.escape(al)}(?![A-Za-z0-9_\u0B80-\u0BFF])"
                if re.search(pattern, raw):
                    best = max(best, 0.96 if len(al) >= 5 else 0.90)
                elif al in raw and len(al) >= 5:
                    best = max(best, 0.88)
            if best > 0.0:
                matches.append((best, dist))

        if not matches:
            return StatewideResolution(resolved=False, abstained=True, reason="no_tn_district_match")

        matches.sort(key=lambda x: x[0], reverse=True)
        if len(matches) >= 2 and abs(matches[0][0] - matches[1][0]) < 0.05:
            return StatewideResolution(
                resolved=False,
                abstained=True,
                reason=f"ambiguous_districts:{matches[0][1]['name']}_vs_{matches[1][1]['name']}",
            )

        score, dist = matches[0]
        lb_type = dist["local_body_type"]
        dept = None
        channel = "cm_cell_email"
        if category:
            routing = self.taxonomy.get("local_body_routing", {}).get(lb_type, {}).get(category, {})
            dept = routing.get("department")
            cand_ch = routing.get("default_channel", channel)
            channel = "cm_cell_email" if (cand_ch == "gcc_pgrs" and dist.get("name") != "Chennai") else cand_ch

        return StatewideResolution(
            resolved=True,
            abstained=False,
            reason="matched_tn_district_ward_abstained",
            district_code=dist["code"],
            district_name=dist["name"],
            local_body_type=lb_type,
            local_body=dist["local_body"],
            ward=None,  # Explicitly abstained outside verified ward landmarks
            department=dept or dist["local_body"],
            default_channel=channel,
            confidence=score,
        )
