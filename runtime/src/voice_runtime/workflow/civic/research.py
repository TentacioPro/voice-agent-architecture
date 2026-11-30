"""Tamil Nadu research data (D039) and the deterministic router over it.

The data is a draft under the directory owner. A route is `resolved` only when its intent route is
confirmed and at least one confirmed, unflagged channel backs it; anything else is `review` and is
never acted on. The research data carries no LGD codes, so without a pinned LGD pack no result claims a
jurisdiction check. With a pack passed in explicitly (D046, D048), `CivicPlugin` adds LGD codes and reports
`matched`, `mismatch`, `ambiguous`, or `not_available`; only `matched` leaves a route's status as it was.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .vocab.lgd import LgdIndex

DATA_VERSION = "2026-11-29"
ASSETS = Path(__file__).resolve().parent / "assets"
DATA_DIR = ASSETS / "data" / "tn_research" / DATA_VERSION
OVERLAY = ASSETS / "data" / "tn_research" / "layer3_overlay.json"
CORRECTIONS = ASSETS / "data" / "tn_research" / "corrections.json"

AGENT_USE_ORDER = ("submit_with_mandate", "prefilled_handoff", "tell_citizen")
LEVEL_OF_AREA = {
    "gcc": "corporation",
    "corporation": "corporation",
    "municipality": "municipality",
    "town_panchayat": "panchayat",
    "village_panchayat": "panchayat",
}
# Intent -> directory issue types a local body's own channel must list.
ISSUE_TYPES = {
    "streetlight_out": "streetlight",
    "garbage_not_collected": "garbage",
    "drainage_sewage_overflow": "drains",
    "drinking_water_supply": "water",
    "road_damage_pothole": "roads",
    "stray_animals": "stray_animals",
}

_TA_FOLD = str.maketrans({"ள": "ல", "ழ": "ல", "ண": "ன", "ற": "ர", "ந": "ன"})
_TOKEN = re.compile(r"[a-z0-9஀-௿]+")


def fold(text: str) -> str:
    """Case, Unicode and common Tamil spelling variants (ள/ல/ழ, ண/ன/ந, ற/ர) folded for matching."""
    return unicodedata.normalize("NFC", text or "").casefold().translate(_TA_FOLD)


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(fold(text))


def _tok_match(want: str, got: str) -> bool:
    return got == want or (len(want) >= 4 and got.startswith(want))


def find_phrase(phrase: list[str], toks: list[str], max_gap: int = 0) -> int | None:
    """Index where `phrase` matches `toks` in order (each token exact, or a prefix when 4+ chars)."""
    if not phrase:
        return None
    for start, t in enumerate(toks):
        if not _tok_match(phrase[0], t):
            continue
        i, ok = start, True
        for want in phrase[1:]:
            j = next((k for k in range(i + 1, min(len(toks), i + 2 + max_gap)) if _tok_match(want, toks[k])), None)
            if j is None:
                ok = False
                break
            i = j
        if ok:
            return start
    return None


@dataclass(frozen=True)
class LgdOption:
    """One answer that would settle an ambiguous place: an LGD body (or place) by its official name."""

    lgd_code: str
    name: str
    district: str | None


@dataclass(frozen=True)
class Place:
    district: str | None
    local_body: str | None
    area_type: str | None
    score: float = 1.0
    source: str = ""
    lgd_code: str | None = None  # the LGD entity the caller named (village, panchayat, or urban body)
    lgd_name: str | None = None  # its official name; never a recognition alias
    lgd_body: str | None = None  # the LGD local body with jurisdiction
    lgd_village: str | None = None  # the LGD village, for the block cross-check
    lgd_options: tuple[LgdOption, ...] = ()  # set when the name fits several places
    lgd_disambiguate_by: str | None = None  # "district", then "panchayat"
    lgd_conflicts: tuple[LgdOption, ...] = ()  # other LGD local bodies the spoken alias names (the guard)

    def __post_init__(self) -> None:
        for name in ("lgd_options", "lgd_conflicts"):
            value = getattr(self, name)
            if value and not isinstance(value[0], LgdOption):  # loaded from a stored draft
                object.__setattr__(self, name, tuple(LgdOption(**o) for o in value))
            elif isinstance(value, list):
                object.__setattr__(self, name, tuple(value))

    @property
    def level(self) -> str | None:
        if self.area_type is None:
            return "district" if self.district else None
        return LEVEL_OF_AREA.get(self.area_type, self.area_type)


@dataclass(frozen=True)
class DataRef:
    file: str
    version: str
    record_id: str


@dataclass(frozen=True)
class RoutingResult:
    status: str = "unresolved"  # resolved | review | unresolved
    intent: str | None = None
    department: str | None = None
    channels: tuple[str, ...] = ()
    local_body: str | None = None
    level: str | None = None
    agent_use: str | None = None
    confirmed: bool = False
    source: tuple[DataRef, ...] = ()
    reason: str = ""
    contracts: tuple[str, ...] = ()
    lgd_code: str | None = None
    jurisdiction_check: str = "not_available"  # matched | mismatch | ambiguous | not_available
    lgd_parent_code: str | None = None  # a village panchayat's union, from the local-body hierarchy
    disambiguate_by: str | None = None  # what the turn contract should ask: "district", then "panchayat"
    jurisdiction_options: tuple[LgdOption, ...] = ()
    jurisdiction_flags: tuple[str, ...] = ()  # open reviewer findings on the joined body, e.g. kind_conflict_open


@dataclass(frozen=True)
class Reading:
    """What the router read from one utterance."""

    intent: str | None
    intent_candidates: tuple[str, ...]
    place: Place | None
    place_candidates: tuple[Place, ...]
    location_spoken: str | None
    location_precise: bool
    generic_landmark: bool
    road_class: str
    place_phrase: str | None = None  # the words that named the place
    place_from_alias: bool = False  # named by a district-file alias, not the local body's own name


def _is_tamil(s: str) -> bool:
    return any("஀" <= ch <= "௿" for ch in s)


def district_localities(districts: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """(district, name) for each Latin-script sub-area in the district file: its localities."""
    out = []
    for d in districts:
        aliases = [a for a in d.get("aliases", []) if not a.lower().startswith("ward ")]
        city = _city_level(aliases)
        out += [(d["name"], a) for a in aliases if a not in city and not _is_tamil(a)]
    return out


def _city_level(aliases: list[str]) -> set[str]:
    """The district file lists a district's own names first (Latin, then Tamil script), then its sub-areas.

    The leading run through the first block of Tamil-script names is city level; later aliases
    (Gandhipuram, Thillai Nagar, Velachery) are sub-areas and count as location detail.
    """
    out: set[str] = set()
    seen_tamil = False
    for a in aliases:
        if _is_tamil(a):
            seen_tamil = True
        elif seen_tamil:
            break
        out.add(a)
    return out


@dataclass
class _Mention:
    start: int
    end: int
    place: Place
    rank: int  # 0 local-body name, 1 district or city name, 2 sub-area alias


@dataclass
class Router:
    intents: dict[str, dict[str, Any]]
    channel_by_id: dict[str, dict[str, Any]]
    contracts: dict[str, dict[str, Any]]
    crosswalk: dict[str, str | None]
    contract_only_agent_use: dict[str, str]
    districts: list[dict[str, Any]]
    overlay: dict[str, Any]
    corrections_version: str = "none"  # the reviewed corrections applied to the rows, if any
    alias_corrections: list[dict[str, Any]] = field(default_factory=list)  # district-file aliases moved to a body
    _gazetteer: list[tuple[list[str], Place, int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        for group in ("qualifiers", "locatives"):
            self.overlay[group] = {k: {fold(w) for w in v} for k, v in self.overlay[group].items()}
        rows = list(self.channel_by_id.values())
        self._local_rows: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            if r["level"] in ("corporation", "municipality") and r["district"]:
                self._local_rows.setdefault(r["department"], []).append(r)
        by_name: dict[str, Place] = {}
        for dept, rs in self._local_rows.items():
            name = rs[0]["place_name"]
            if not name or rs[0]["district"] == "Chennai":
                continue
            area = "corporation" if rs[0]["level"] == "corporation" else "municipality"
            by_name[name] = Place(rs[0]["district"], dept, area, 0.97, f"channels.json:{rs[0]['id']}")
        by_body = {p.local_body: p for p in by_name.values()}
        for name, p in by_name.items():
            self._gazetteer.append((tokens(name), p, 0))
        moved = {(c["district"], c["alias"]): c for c in self.alias_corrections}
        for d in self.districts:
            primary = self._primary_local_body(d["name"])
            aliases = [a for a in d.get("aliases", []) if not a.lower().startswith("ward ")]
            city = _city_level(aliases)
            for alias in [d["name"], *aliases]:
                fix = moved.pop((d["name"], alias), None)
                if fix is not None:  # a reviewed correction: the alias names this body itself
                    if primary.local_body != fix["from"] or fix["to"] not in by_body:
                        raise ValueError(f"alias correction for {alias!r} no longer fits the district file")
                    self._gazetteer.append((tokens(alias), by_body[fix["to"]], 0))
                    continue
                self._gazetteer.append((tokens(alias), primary, 1 if alias == d["name"] or alias in city else 2))
        if moved:
            raise ValueError(f"alias corrections name aliases the district file does not have: {sorted(moved)}")
        self._gazetteer.sort(key=lambda g: -len(g[0]))

    def _primary_local_body(self, district: str) -> Place:
        if district == "Chennai":
            return Place("Chennai", "Greater Chennai Corporation", "gcc", 0.95, "tn_38_districts.json:TN-CHN")
        corps = [d for d, rs in self._local_rows.items() if rs[0]["district"] == district and rs[0]["level"] == "corporation"]
        munis = [d for d, rs in self._local_rows.items() if rs[0]["district"] == district and rs[0]["level"] == "municipality"]
        named = [d for d in corps + munis if (self._local_rows[d][0]["place_name"] or "").casefold() == district.casefold()]
        pick = (named or (corps if len(corps) == 1 else []) or [None])[0]
        if pick is None:
            return Place(district, None, None, 0.6, "tn_38_districts.json")
        row = self._local_rows[pick][0]
        area = "corporation" if row["level"] == "corporation" else "municipality"
        return Place(district, pick, area, 0.95, f"channels.json:{row['id']}")

    # ---- reading an utterance ----

    def read(self, text: str) -> Reading:
        toks_orig = (text or "").split()
        toks = tokens(text)
        cleaned = self._strip(fold(text), self.overlay["road_name_patterns"])
        place_toks = tokens(cleaned)
        mentions = self._mentions(place_toks)
        place = None
        best = min(mentions, key=lambda m: (m.rank, m.start)) if mentions else None
        if best is not None:
            place = self._qualify(best, place_toks)
        landmark_toks = [tokens(p) for p in self.overlay["generic_landmarks"]]
        generic_landmark = any(find_phrase(p, toks) is not None for p in landmark_toks)
        intent_toks = tokens(self._strip(fold(text), self.overlay["generic_landmarks"]))
        intent, cands = self._intent(intent_toks)
        intent_words = [tokens(kw) for kw in self._keywords(intent)] if intent else []
        spoken, precise = self._location_spoken(toks_orig, mentions, place_toks, intent_words)
        return Reading(
            intent=intent,
            intent_candidates=cands,
            place=place,
            place_candidates=tuple(dict.fromkeys(self._qualify(m, place_toks) for m in mentions)),
            location_spoken=spoken,
            location_precise=precise,
            generic_landmark=generic_landmark,
            road_class=self._road_class(toks),
            place_phrase=" ".join(place_toks[best.start : best.end]) if best else None,
            place_from_alias=best is not None and best.rank > 0,
        )

    @staticmethod
    def _strip(folded: str, phrases: list[str]) -> str:
        for p in phrases:
            folded = re.sub(p if p.startswith("(?") else re.escape(fold(p)), " ", folded)
        return folded

    def _mentions(self, toks: list[str]) -> list[_Mention]:
        found: list[_Mention] = []
        taken: set[int] = set()
        for phrase, place, rank in self._gazetteer:
            for start in range(len(toks)):
                if start in taken or start + len(phrase) > len(toks):
                    continue
                if all(_tok_match(w, toks[start + i]) for i, w in enumerate(phrase)):
                    span = set(range(start, start + len(phrase)))
                    if span & taken:
                        continue
                    taken |= span
                    found.append(_Mention(start, start + len(phrase), place, rank))
        return found

    def _qualify(self, m: _Mention, toks: list[str]) -> Place:
        """'<district> district' or a village/town-panchayat word moves the place off the city body."""
        q = self.overlay["qualifiers"]
        after = toks[m.end : m.end + 1]
        is_district = any(t in q["district"] for t in after)
        village = any(any(_tok_match(w, t) for w in q["village"]) for t in toks)
        town = any(find_phrase(tokens(w), toks) is not None for w in q["town_panchayat"])
        d = m.place.district
        if village:
            return Place(d, f"{d} district (village panchayat)", "village_panchayat", 0.7, m.place.source)
        if town:
            return Place(d, f"{d} district (town panchayat)", "town_panchayat", 0.7, m.place.source)
        if is_district:
            return Place(d, f"{d} district", None, 0.7, m.place.source)
        return m.place

    def _keywords(self, intent: str) -> list[str]:
        return [*self.intents[intent]["keywords"], *self.overlay["intent_keywords"].get(intent, [])]

    def _intent(self, toks: list[str]) -> tuple[str | None, tuple[str, ...]]:
        extra = self.overlay["intent_keywords"]
        scored: list[tuple[int, int, str]] = []
        for name, it in self.intents.items():
            hits = []
            for kw in [*it["keywords"], *extra.get(name, [])]:
                pos = find_phrase(tokens(kw), toks, max_gap=2)
                if pos is not None:
                    hits.append(pos)
            if hits:
                scored.append((-len(hits), min(hits), name))
        scored.sort()
        return (scored[0][2] if scored else None), tuple(s[2] for s in scored)

    def _road_class(self, toks: list[str]) -> str:
        for cls, phrases in self.overlay["road_classes"].items():
            if any(find_phrase(tokens(p), toks) is not None for p in phrases):
                return cls
        return "local"

    def _location_spoken(
        self, orig: list[str], mentions: list[_Mention], place_toks: list[str], intent_words: list[list[str]]
    ) -> tuple[str | None, bool]:
        """The caller's place phrase, up to the first locative; it never includes the intent's words."""
        loc = self.overlay["locatives"]
        words = [fold(w).strip(",.;:!?") for w in orig]

        def is_locative(w: str) -> bool:
            return w in loc["words"] or any(w.endswith(s) for s in loc["suffixes"])

        end = next((i for i, w in enumerate(words) if is_locative(w)), None)
        place_words = {t for m in mentions if m.rank < 2 for t in place_toks[m.start : m.end]}
        if end is None:
            if not mentions:
                return None, False
            span = [w for w in orig if any(_tok_match(p, t) for t in tokens(w) for p in place_words)]
            return (" ".join(span) or None), False
        mention_words = {t for m in mentions for t in place_toks[m.start : m.end]}

        def has_place(w: str) -> bool:
            return any(_tok_match(p, t) for t in tokens(w) for p in mention_words)

        def has_intent(w: str) -> bool:
            return any(_tok_match(k, t) for t in tokens(w) for kw in intent_words for k in kw)

        first_place = next((i for i in range(end + 1) if has_place(orig[i])), None)
        if first_place is not None:
            start = first_place
        else:
            start = 1 + max((i for i in range(end) if has_intent(orig[i])), default=-1)
        span = orig[start : end + 1]
        rest = []
        for w in span:
            for t in tokens(w):
                if t in place_words or any(_tok_match(p, t) for p in place_words):
                    continue
                if t in loc["words"] or t in loc["filler"] or t in loc["suffix_tokens"]:
                    continue
                rest.append(t)
        return " ".join(span).strip(",.;:!? "), bool(rest)

    # ---- routing ----

    def route_for(self, intent: str | None, place: Place | None, road_class: str = "local") -> RoutingResult:
        if intent is None:
            return RoutingResult(reason="no intent", local_body=place.local_body if place else None)
        it = self.intents[intent]
        if place is None or place.area_type is None:
            return RoutingResult(
                status="unresolved" if place is None else "review",
                intent=intent,
                local_body=place.local_body if place else None,
                level=place.level if place else None,
                reason="no place" if place is None else "place has no local body type",
            )
        routes = [r for r in it["routes"] if r["area_type"] == place.area_type]
        if intent == "road_damage_pothole":
            routes = [r for r in routes if r["road_class"] == road_class] or routes
        route = routes[0]
        refs = [DataRef("intent_routing.json", DATA_VERSION, f"{intent}/{place.area_type}/{route['road_class'] or '-'}")]
        contracts = [c for c in route["channels"] if c["scope"] in (None, place.local_body)]
        usable: list[tuple[str, str]] = []  # (agent_use, label)
        held: list[str] = []
        for c in contracts:
            target = self.crosswalk.get(c["contract_id"])
            if target and target.startswith("district:"):
                target = f"dist-{(place.district or '').lower()}-{target.split(':', 1)[1]}"
            row = self.channel_by_id.get(target) if target else None
            if row is not None:
                if row["confirmed"] and not row["review"]:
                    usable.append((row["agent_use"], row["id"]))
                    refs.append(DataRef("channels.json", DATA_VERSION, row["id"]))
                else:
                    held.append(row["id"])
            elif c["contract_id"] in self.contract_only_agent_use:
                contract = self.contracts.get(c["contract_id"], {})
                if contract.get("confirmed"):
                    usable.append((self.contract_only_agent_use[c["contract_id"]], c["contract_id"]))
                    refs.append(DataRef("intent_routing.json", DATA_VERSION, f"contract/{c['contract_id']}"))
                else:
                    held.append(c["contract_id"])
        if route["owner"] == "local_body" and place.local_body in self._local_rows:
            want = ISSUE_TYPES.get(intent, "civic")
            for row in self._local_rows[place.local_body]:
                if want in row["issue_types"]:
                    if row["confirmed"] and not row["review"]:
                        usable.append((row["agent_use"], row["id"]))
                        refs.append(DataRef("channels.json", DATA_VERSION, row["id"]))
                    else:
                        held.append(row["id"])
        agent_use = min((u for u, _ in usable), key=AGENT_USE_ORDER.index, default=None)
        confirmed = route["confirmed"] and bool(usable)
        reasons = []
        if not route["confirmed"]:
            reasons.append("unconfirmed route")
        if not usable:
            reasons.append("no confirmed channel")
        return RoutingResult(
            status="resolved" if confirmed else "review",
            intent=intent,
            department=route["department"],
            channels=tuple(dict.fromkeys(label for _, label in usable)),
            local_body=place.local_body,
            level=place.level,
            agent_use=agent_use,
            confirmed=confirmed,
            source=tuple(refs),
            reason="; ".join(reasons) or "confirmed route and channel",
            contracts=tuple(c["contract_id"] for c in contracts),
        )

    def asks(self, intent: str) -> list[dict[str, Any]]:
        return [a for a in self.intents[intent]["ask"] if "aadhaar" not in a["slot"].lower()]


@dataclass
class ResearchData:
    intents: list[dict[str, Any]]
    channels: list[dict[str, Any]]
    contracts: list[dict[str, Any]]
    channel_by_id: dict[str, dict[str, Any]]
    manifest: dict[str, Any]
    router: Router


def apply_corrections(channels: list[dict[str, Any]], corrections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reviewed corrections to research rows, each recorded on the row it changes with its source.

    A correction must still fit: every row of its department must hold the stale `from` value, or the
    load fails, so a re-import that already fixed the row (or changed it otherwise) is noticed.
    """
    out = [dict(c) for c in channels]
    for fix in corrections:
        rows = [r for r in out if r["department"] == fix["department"]]
        if not rows or any(r.get(fix["field"]) != fix["from"] for r in rows):
            raise ValueError(f"correction for {fix['department']!r} {fix['field']} no longer fits the research rows")
        for r in rows:
            r[fix["field"]] = fix["to"]
            r["corrections"] = [*r.get("corrections", []), fix]
    return out


def _json(p: Path) -> Any:
    return json.loads(p.read_text("utf-8"))


@cache
def load_research() -> ResearchData:
    ir = _json(DATA_DIR / "intent_routing.json")
    corrections = _json(CORRECTIONS)
    ch = apply_corrections(_json(DATA_DIR / "channels.json")["channels"], corrections["corrections"])
    by_id = {c["id"]: c for c in ch}
    router = Router(
        intents={i["intent"]: i for i in ir["intents"]},
        channel_by_id=by_id,
        contracts={c["channel_id"]: c for c in ir["channel_contracts"]},
        crosswalk=ir["crosswalk"],
        contract_only_agent_use=ir["contract_only_agent_use"],
        districts=_json(ASSETS / "data/geo/tn_38_districts.json")["districts"],
        overlay=_json(OVERLAY),
        corrections_version=corrections["version"],
        alias_corrections=corrections.get("alias_corrections", []),
    )
    return ResearchData(ir["intents"], ch, ir["channel_contracts"], by_id, _json(DATA_DIR / "MANIFEST.json"), router)


class CivicPlugin:
    """The civic grievance domain plug-in (D044): the research router behind the generic session."""

    name = "civic_grievance_tn"

    def __init__(self, router: Router | None = None, lgd: LgdIndex | None = None) -> None:
        self.router = router or load_research().router
        self.lgd = lgd  # a verified LGD pack, passed in explicitly; None reports no jurisdiction check (D046)
        self.version = (f"{DATA_VERSION}+overlay-{self.router.overlay.get('version', 'none')}"
                        f"+corrections-{self.router.corrections_version}")
        if lgd is not None:
            self.version += f"+{lgd.ref}"
            self._stop = self._stopwords()

    def read(self, text: str) -> Reading:
        r = self.router.read(text)
        return self._lgd_read(r, text) if self.lgd is not None else r

    def route_for(self, intent: str | None, place: Place | None, road_class: str = "local") -> RoutingResult:
        res = self.router.route_for(intent, place, road_class)
        return self._lgd_route(res, place) if self.lgd is not None else res

    # ---- LGD jurisdiction (D048) ----

    def _stopwords(self) -> set[str]:
        """Words that are never a place on their own: intent keywords, locatives, landmarks, qualifiers."""
        ov = self.router.overlay
        words = {t for name in self.router.intents for kw in self.router._keywords(name) for t in tokens(kw)}
        for group in ("words", "filler", "suffix_tokens"):
            words |= set(ov["locatives"].get(group, []))
        words |= {t for p in ov["generic_landmarks"] for t in tokens(p)}
        words |= {t for q in ov["qualifiers"].values() for t in q}
        return words

    def _lgd_read(self, r: Reading, text: str) -> Reading:
        assert self.lgd is not None
        mentions = self.lgd.mentions(text, self._stop, localities=True)
        if r.place is not None:  # the research gazetteer resolved the place; LGD adds its code
            cands = tuple(dict.fromkeys(self._lgd_enrich(p, mentions) for p in r.place_candidates))
            place = self._lgd_enrich(r.place, mentions)
            if r.place_from_alias and r.place_phrase:
                place = self._alias_guard(place, r.place_phrase)
            return replace(r, place=place, place_candidates=cands)
        if not mentions:
            return r
        places = mentions[0]
        if len(places) == 1:
            m = places[0]
            p = self._locality_place(m) if m.kind == "locality" else self._lgd_place(m)
            return replace(r, place=p, place_candidates=(p,))
        districts = {m.district for m in places}
        by = "district" if len(districts) > 1 else "panchayat"
        options = tuple(self._locality_option(m) if m.kind == "locality" else
                        LgdOption(m.bodies[0].lgd_code if len(m.bodies) == 1 else m.lgd_code,
                                  m.bodies[0].name if len(m.bodies) == 1 else m.name, m.district) for m in places)
        p = Place(districts.pop() if len(districts) == 1 else None, None, None, 0.5, f"{self.lgd.ref}:ambiguous",
                  lgd_name=places[0].name, lgd_options=options, lgd_disambiguate_by=by)
        return replace(r, place=p, place_candidates=(p,))

    def _locality_place(self, m: Any) -> Place:
        """A research locality named by its Tamil-script alias: the research body for its district."""
        p = self.router._primary_local_body(m.district)
        return self._lgd_enrich(replace(p, source=f"{self.lgd.ref if self.lgd else ''}:{m.entry_id}"), [])

    def _locality_option(self, m: Any) -> LgdOption:
        p = self.router._primary_local_body(m.district)
        body = self.lgd.joined_body(p.local_body) if self.lgd is not None else None
        if body is not None:
            return LgdOption(body.lgd_code, body.name, m.district)
        return LgdOption("", p.local_body or f"{m.district} district", m.district)

    def _alias_guard(self, place: Place, phrase: str) -> Place:
        """A district-file alias that names other LGD local bodies, and not the mapped one, is a conflict."""
        assert self.lgd is not None
        if place.lgd_body is None or place.area_type in ("village_panchayat", "town_panchayat"):
            return place
        named = self.lgd.bodies_named(phrase)
        if not named or place.lgd_body in named:
            return place
        return replace(place, lgd_conflicts=tuple(LgdOption(b.lgd_code, b.name, b.district) for b in named.values()))

    def _lgd_place(self, m: Any) -> Place:
        assert self.lgd is not None
        src = f"{self.lgd.ref}:{m.entry_id}"
        village = m.lgd_code if m.kind == "village" else None
        if len(m.bodies) == 1:
            b = m.bodies[0]
            return Place(b.district if b.district is not None else m.district, b.name, LGD_AREA.get(b.kind), 0.9, src,
                         lgd_code=m.lgd_code, lgd_name=m.name, lgd_body=b.lgd_code, lgd_village=village)
        if len(m.bodies) > 1:  # a revenue village split across panchayats: ask which
            options = tuple(LgdOption(b.lgd_code, b.name, b.district) for b in m.bodies)
            return Place(m.district, None, None, 0.6, src, lgd_code=m.lgd_code, lgd_name=m.name,
                         lgd_village=village, lgd_options=options, lgd_disambiguate_by="panchayat")
        return Place(m.district, None, None, 0.6, src, lgd_code=m.lgd_code, lgd_name=m.name, lgd_village=village)

    def _lgd_enrich(self, p: Place, mentions: list[tuple[Any, ...]]) -> Place:
        assert self.lgd is not None
        if p.area_type in ("village_panchayat", "town_panchayat"):  # "<district> district village": find which one
            same = [m for places in mentions for m in places
                    if m.district == p.district and any(LGD_AREA.get(b.kind) == p.area_type for b in m.bodies)]
            return self._lgd_place(same[0]) if len(same) == 1 else p
        body = self.lgd.joined_body(p.local_body)
        if body is None:  # an unjoined research body reports not_available until a reviewer confirms a pair
            return p
        return replace(p, lgd_code=body.lgd_code, lgd_name=body.name, lgd_body=body.lgd_code)

    def _lgd_route(self, res: RoutingResult, place: Place | None) -> RoutingResult:
        assert self.lgd is not None
        if place is None:
            return res
        if place.lgd_options:
            return _to_review(replace(res, jurisdiction_check="ambiguous", disambiguate_by=place.lgd_disambiguate_by,
                                      jurisdiction_options=place.lgd_options),
                              f"the place fits several LGD entries; ask for the {place.lgd_disambiguate_by}")
        body = self.lgd.body(place.lgd_body)
        if body is None:
            return res
        res = replace(res, lgd_code=body.lgd_code,
                      lgd_parent_code=body.parent_lgd if body.kind == "village_panchayat" else None)
        if place.lgd_conflicts:
            names = ", ".join(f"{o.name} ({o.lgd_code})" for o in place.lgd_conflicts)
            return _to_review(replace(res, jurisdiction_check="mismatch", jurisdiction_flags=("name_names_other_body",),
                                      jurisdiction_options=place.lgd_conflicts),
                              f"the spoken name also names {names}, not {body.name} ({body.lgd_code})")
        if body.district is None:
            return _to_review(replace(res, jurisdiction_check="not_available"),
                              "the LGD body has no district in the coverage report (a recorded gap)")
        conflicts = [c for c in (self.lgd.joins.get(place.local_body or "") or {}).get("open_conflicts", [])
                     if c.get("status") == "open"]
        kind_open = next((c for c in conflicts if c["field"] == "kind" and c["lgd"] == body.kind
                          and c["research"] == place.area_type), None)
        if kind_open and (not place.district or body.district == place.district):
            # a reviewer's recorded finding: keep the research kind, flag it, and send the route to review
            return _to_review(replace(res, jurisdiction_check="mismatch", jurisdiction_flags=("kind_conflict_open",)),
                              f"open kind conflict: research says {kind_open['research']}, LGD says "
                              f"{kind_open['lgd']}; the research kind stands until {kind_open['until']}")
        if (place.district and body.district != place.district) or body.kind not in LGD_COMPATIBLE.get(
                place.area_type or "", ()):
            return _to_review(replace(res, jurisdiction_check="mismatch"),
                              "the LGD body's district or type disagrees with the route's place")
        if place.lgd_village and place.lgd_village in self.lgd.union_mismatch:
            return _to_review(replace(res, jurisdiction_check="mismatch"),
                              "the block report disagrees with the panchayat's union")
        return replace(res, jurisdiction_check="matched")

    def asks(self, intent: str) -> list[dict[str, Any]]:
        return self.router.asks(intent)


LGD_AREA = {"corporation": "corporation", "municipality": "municipality", "town_panchayat": "town_panchayat",
            "village_panchayat": "village_panchayat"}
LGD_COMPATIBLE = {"gcc": {"corporation"}, "corporation": {"corporation"}, "municipality": {"municipality"},
                  "town_panchayat": {"town_panchayat"}, "village_panchayat": {"village_panchayat"}}


def _to_review(res: RoutingResult, why: str) -> RoutingResult:
    """A jurisdiction problem never leaves a route resolved; it goes to review with the reason."""
    reason = f"{res.reason}; {why}" if res.reason else why
    return replace(res, status="review" if res.status == "resolved" or res.intent else res.status,
                   confirmed=False, reason=reason)
