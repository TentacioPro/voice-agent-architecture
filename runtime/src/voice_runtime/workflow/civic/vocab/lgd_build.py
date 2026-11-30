"""Build the Tamil Nadu LGD pack from official Local Government Directory downloads (D048). Offline only.

Raw files are untrusted data. Each is identified by its header row and read with the SpreadsheetML
reader (the site's `.xls`) or the csv module, size-limited and NFC-normalized; a report whose title
names another state is refused. Rows that do not fit are counted and dropped, never guessed at.

Names follow the D048 amendment: `names.official` holds LGD names, and Tamil district names from the
Layer 3 labels, each citing its source; only these may be spoken or written into a petition.
`names.recognition` holds derived forms for matching only, each naming its rule and the official
name it came from.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import spreadsheetml as sx  # offline only: the builder needs the dev dependency defusedxml
from .lgd import phonetic_key

STATE_CODE = "33"
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_FIELD = 256
LICENCE = "LGD-copyright-policy"
LICENCE_URL = "https://lgdirectory.gov.in/copyRightPolicy.do"
ATTRIBUTION = "Local Government Directory (lgdirectory.gov.in), Ministry of Panchayati Raj, Government of India"
SOURCE_URL = "https://lgdirectory.gov.in/downloadDirectory.do"
LABELS_SOURCE = "layer3_labels"
LABELS_FILE = "assets/config/prompts/civic_prompts.yaml#labels.districts"
VILLAGE_STATUSES = ("Inhabitant", "Un-Inhabitant", "Forest")

# LGD district spellings that differ from the 38 names in geo/tn_38_districts.json.
DISTRICT_NAMES = {
    "kanchipuram": "Kancheepuram",
    "kanyakumari": "Kanniyakumari",
    "the nilgiris": "Nilgiris",
    "thoothukkudi": "Thoothukudi",
    "tuticorin": "Thoothukudi",
    "villupuram": "Viluppuram",
    "thiruvallur": "Tiruvallur",
    "thiruvarur": "Tiruvarur",
    "thiruvannamalai": "Tiruvannamalai",
    "tiruchchirappalli": "Tiruchirappalli",
    "tirupattur": "Tirupathur",
    "sivagangai": "Sivaganga",
}

# Report -> (columns it must have, columns it must not have), normalized. Exactly one may match.
SIGNATURES: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "gp_mapping": (frozenset({"villagecode", "localbodycode", "districtcensus2011code"}), frozenset({"blockcode"})),
    "ulb_coverage": (frozenset({"localbodycode", "villagecode", "subdistrictcode"}),
                     frozenset({"districtcensus2011code", "blockcode"})),
    "villages": (frozenset({"villagecode", "villageversion", "villagestatus"}), frozenset({"localbodycode"})),
    "pri_local_bodies": (frozenset({"localbodytypecode", "localbodytypename", "parentlocalbodycode"}), frozenset()),
    "urban_local_bodies": (frozenset({"localbodycode", "localbodyversion", "localbodytypename"}),
                           frozenset({"parentlocalbodycode", "villagecode"})),
    "ulb_ward_coverage": (frozenset({"localbodycode", "wardcode", "districtcode", "subdistrictcode"}),
                          frozenset({"villagecode"})),
    "ulb_wards": (frozenset({"localbodycode", "wardcode"}), frozenset({"villagecode", "districtcode"})),
    "blocks": (frozenset({"blockcode", "blockversion"}), frozenset({"villagecode"})),
    "block_villages": (frozenset({"blockcode", "villagecode", "districtcode"}),
                       frozenset({"localbodycode", "blockversion", "villageversion"})),
    "subdistricts": (frozenset({"subdistrictcode", "subdistrictversion"}), frozenset({"villagecode"})),
    "districts": (frozenset({"districtcode", "districtversion"}),
                  frozenset({"subdistrictcode", "blockcode", "villagecode", "localbodycode"})),
}
REQUIRED_REPORTS = ("districts", "pri_local_bodies", "urban_local_bodies", "villages", "gp_mapping")
# An urban body's district comes from one of these coverage reports, never from names.
ULB_DISTRICT_REPORTS = ("ulb_ward_coverage", "ulb_coverage")

# Reports allowed past the reader's default limits, chosen by header signature only (never by file name).
# The ULB ward-coverage download is 85 MB and about 103k rows for Tamil Nadu.
REPORT_LIMITS: dict[str, sx.Limits] = {"ulb_ward_coverage": sx.Limits(max_bytes=128 * 1024 * 1024, max_rows=250_000)}

_NON_ALNUM = re.compile(r"[^0-9a-z]+")
_CODE = re.compile(r"^\d{1,7}$")
_STATE_IN_TITLE = re.compile(r"state\s*code\s*:\s*(\d+)", re.IGNORECASE)


def norm_header(h: str) -> str:
    """'Village Name (In English)' -> 'villagenameinenglish'; 'Sub-District Code' -> 'subdistrictcode'."""
    return _NON_ALNUM.sub("", unicodedata.normalize("NFC", h or "").casefold())


def clean(value: str | None) -> str:
    v = re.sub(r"\s+", " ", unicodedata.normalize("NFC", (value or "").strip()))
    return v[:MAX_FIELD]


def code(value: str) -> str:
    """LGD codes as digits; the SpreadsheetML serial column can read '1.0'."""
    return value[:-2] if value.endswith(".0") else value


def is_tamil(text: str) -> bool:
    return any("஀" <= ch <= "௿" for ch in text)


@dataclass
class Report:
    name: str
    path: Path
    sha256: str
    bytes: int
    rows: list[dict[str, str]]
    title: tuple[str, ...] = ()
    limits_override: dict[str, int] | None = None
    dropped: Counter[str] = field(default_factory=Counter)


def identify(headers: Iterable[str]) -> str | None:
    hs = {norm_header(h) for h in headers}
    matches = [name for name, (need, never) in SIGNATURES.items() if need <= hs and not (never & hs)]
    if len(matches) > 1:
        raise ValueError(f"header matches several LGD reports: {matches}")
    return matches[0] if matches else None


def _xml_grid(path: Path) -> tuple[str | None, dict[str, int] | None, tuple[str, ...], list[str], list[list[str]]]:
    """Identify a SpreadsheetML report from its first rows, then read it under that report's limits."""
    ceiling = max([sx.MAX_FILE_BYTES, *(v.max_bytes for v in REPORT_LIMITS.values())])
    name = identify(sx.peek_header(path, ceiling))
    limits = REPORT_LIMITS.get(name) if name else None
    t = sx.read_table(path, limits)  # None keeps the reader's defaults
    override = {"max_bytes": limits.max_bytes, "max_rows": limits.max_rows} if limits else None
    return name, override, t.title, list(t.header), [list(r) for r in t.rows]


def _grid(path: Path, data: bytes) -> tuple[tuple[str, ...], list[str], list[list[str]]]:
    """(title rows, header, data rows) from a CSV download."""
    if path.suffix.lower() in (".xls", ".xml"):  # BIFF or HTML under an .xls name is not read as CSV
        raise ValueError(f"{path.name}: not SpreadsheetML XML; its first bytes are {data[:8]!r}")
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))
    for i, row in enumerate(rows[:20]):
        if identify(row):
            return tuple(" ".join(c for c in r if c) for r in rows[:i]), row, rows[i + 1 :]
    return (), [], []


def read_report(path: Path) -> Report | None:
    """Parse one download; None when no header matches a known report."""
    with path.open("rb") as f:
        head = f.read(64)
    override = None
    if head.lstrip()[:5] == b"<?xml":
        name, override, title, header, body = _xml_grid(path)
        digest, size = _digest(path)
    else:
        data = path.read_bytes()
        if len(data) > MAX_FILE_BYTES:
            raise ValueError(f"{path.name}: {len(data)} bytes is over the {MAX_FILE_BYTES} limit")
        title, header, body = _grid(path, data)
        name = identify(header) if header else None
        digest, size = hashlib.sha256(data).hexdigest(), len(data)
    if name is None:
        return None
    states = {m.group(1) for t in title for m in _STATE_IN_TITLE.finditer(t)}
    if states and states != {STATE_CODE}:
        raise ValueError(f"{path.name}: the title names state code {sorted(states)}, not {STATE_CODE}")
    keys = [norm_header(h) for h in header]
    report = Report(name, path, digest, size, [], title, override)
    for raw in body:
        if not any(c.strip() for c in raw):
            continue
        if len(raw) != len(keys):
            report.dropped["column count"] += 1
            continue
        rec = {k: clean(v) for k, v in zip(keys, raw, strict=True)}
        if rec.get("statecode") and rec["statecode"] != STATE_CODE:
            report.dropped["other state"] += 1
            continue
        report.rows.append(rec)
    return report


def _digest(path: Path) -> tuple[str, int]:
    h, n = hashlib.sha256(), 0
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def read_raw_dir(raw_dir: Path | Iterable[Path]) -> dict[str, Report]:
    """Every known report in one folder, or in several folders (one per download)."""
    dirs = [raw_dir] if isinstance(raw_dir, Path) else list(raw_dir)
    reports: dict[str, Report] = {}
    for p in sorted(x for d in dirs for x in d.iterdir()):
        if not p.is_file() or p.suffix.lower() not in (".csv", ".xls", ".xml"):
            continue
        r = read_report(p)
        if r is None:
            continue
        if r.name in reports:
            raise ValueError(f"two files are the {r.name} report: {reports[r.name].path.name}, {p.name}")
        reports[r.name] = r
    missing = [n for n in REQUIRED_REPORTS if n not in reports]
    if not any(n in reports for n in ULB_DISTRICT_REPORTS):
        missing.append(" or ".join(ULB_DISTRICT_REPORTS))
    if missing:
        raise ValueError(f"missing LGD reports: {', '.join(missing)}")
    return reports


def district_name(lgd_name: str, gazetteer: set[str]) -> str | None:
    """The gazetteer's district name for an LGD district name, or None."""
    k = lgd_name.casefold().strip()
    if k in DISTRICT_NAMES:
        return DISTRICT_NAMES[k]
    return next((g for g in gazetteer if g.casefold() == k), None)


ULB_KINDS = (("corporation", "corporation"), ("municipality", "municipality"), ("town panchayat", "town_panchayat"))
PRI_KINDS = (
    ("gram panchayat", "village_panchayat"),
    ("village panchayat", "village_panchayat"),
    ("panchayat samiti", "panchayat_union"),
    ("panchayat union", "panchayat_union"),
    ("zila panchayat", "district_panchayat"),
    ("district panchayat", "district_panchayat"),
)


def _kind(text: str, table: tuple[tuple[str, str], ...], default: str) -> str:
    t = text.casefold()
    return next((kind for word, kind in table if word in t), default)


@dataclass
class Built:
    entries: list[dict[str, Any]]
    joins: dict[str, Any]
    counts: dict[str, Any]
    gaps: list[dict[str, Any]] = field(default_factory=list)
    crosscheck: dict[str, Any] = field(default_factory=dict)


def build(reports: Mapping[str, Report], retrieved_on: str, districts: list[dict[str, Any]],
          research_bodies: list[dict[str, Any]], district_labels_ta: Mapping[str, str],
          reviewed: Mapping[str, Mapping[str, Any]] | None = None,
          not_local_bodies: Mapping[str, Mapping[str, Any]] | None = None) -> Built:
    """Entries for districts, sub-districts, blocks, PRI and urban local bodies, and villages."""

    def prov(*names: str) -> list[dict[str, Any]]:
        """One record per entry; each report's URL, sha256, and attribution are in the manifest's sources."""
        return [{"source": "lgd", "reports": list(names), "retrieved_on": retrieved_on, "licence": LICENCE}]

    tamil_dropped: Counter[str] = Counter()

    def names(report: str, en: str, local: str = "") -> dict[str, Any]:
        official = [{"text": en, "lang": "en", "source": "lgd"}] if en else []
        if local and is_tamil(local):
            official.append({"text": local, "lang": "ta", "source": "lgd"})
        elif local:
            tamil_dropped[report] += 1  # LGD's "(In Local)" column often repeats the English name
        out: dict[str, Any] = {"official": official}
        key = phonetic_key(en)
        if en and key and key != en.casefold():  # empty fields are left out
            out["recognition"] = [{"form": key, "rule": "phonetic_key_v1", "derived_from": en}]
        return out

    def ok_code(c: str, why: Counter[str]) -> bool:
        if _CODE.match(c or ""):
            return True
        why["bad code"] += 1
        return False

    gaz = {d["name"]: d for d in districts}
    entries: dict[str, dict[str, Any]] = {}
    district_of: dict[str, str] = {}  # LGD district code -> gazetteer name

    rep = reports["districts"]
    for r in rep.rows:
        dcode, en = code(r.get("districtcode", "")), r.get("districtnameinenglish") or r.get("districtname", "")
        if not ok_code(dcode, rep.dropped):
            continue
        g = district_name(en, set(gaz))
        if g is None:
            rep.dropped["district not in gazetteer"] += 1
            continue
        district_of[dcode] = g
        n = names("districts", en, r.get("districtnameinlocal", ""))
        provenance = prov("districts")
        label = district_labels_ta.get(g)
        if label and label not in {o["text"] for o in n["official"]}:
            n["official"].append({"text": label, "lang": "ta", "source": LABELS_SOURCE})
            provenance.append({"source": LABELS_SOURCE, "file": LABELS_FILE, "retrieved_on": retrieved_on,
                               "licence": "project", "note": "Layer 3 district labels (D047)"})
        entries[f"lgd:district:{dcode}"] = {
            "id": f"lgd:district:{dcode}", "kind": "district", "lgd_code": dcode, "names": n,
            "parent": {"state_lgd": STATE_CODE}, "gazetteer": {"name": g, "code": gaz[g]["code"]},
            "provenance": provenance}
    unjoined = sorted(set(gaz) - set(district_of.values()))
    if unjoined:
        raise ValueError(f"LGD districts did not join the 38-district gazetteer: {unjoined}")

    def parent(dcode: str | None, **more: Any) -> dict[str, Any]:
        p: dict[str, Any] = {"district_lgd": dcode, "district": district_of.get(dcode) if dcode else None}
        p.update({k: v for k, v in more.items() if v})
        return p

    for rname, kind, code_k, en_k in (
        ("subdistricts", "subdistrict", "subdistrictcode", "subdistrictnameinenglish"),
        ("blocks", "block", "blockcode", "blocknameinenglish"),
    ):
        if rname not in reports:
            continue
        rep = reports[rname]
        local_k = en_k.replace("inenglish", "inlocal")
        for r in rep.rows:
            c, dcode = code(r.get(code_k, "")), code(r.get("districtcode", ""))
            if not ok_code(c, rep.dropped):
                continue
            if dcode not in district_of:
                rep.dropped["no district"] += 1
                continue
            entries[f"lgd:{kind}:{c}"] = {
                "id": f"lgd:{kind}:{c}", "kind": kind, "lgd_code": c,
                "names": names(rname, r.get(en_k, ""), r.get(local_k, "")), "parent": parent(dcode),
                "provenance": prov(rname)}

    # Every village is kept with its LGD status. A village split across several gram panchayats lists them all.
    rep = reports["villages"]
    villages = []
    for r in rep.rows:
        if r.get("villagestatus", "") not in VILLAGE_STATUSES:
            rep.dropped["unknown village status"] += 1
            continue
        villages.append(r)
    village_gps: dict[str, list[str]] = defaultdict(list)
    vp_district: dict[str, str] = {}
    for r in reports["gp_mapping"].rows:
        v, lb, dcode = code(r.get("villagecode", "")), code(r.get("localbodycode", "")), code(r.get("districtcode", ""))
        if _CODE.match(v) and _CODE.match(lb):
            village_gps[v].append(lb)
            if dcode in district_of:
                vp_district.setdefault(lb, dcode)
    village_ulbs: dict[str, list[str]] = defaultdict(list)
    ulb_districts: dict[str, set[str]] = defaultdict(set)
    coverage = [n for n in ULB_DISTRICT_REPORTS if n in reports]
    for rname in coverage:
        for r in reports[rname].rows:
            lb, dcode, v = code(r.get("localbodycode", "")), code(r.get("districtcode", "")), code(r.get("villagecode", ""))
            if _CODE.match(lb) and dcode:  # ward rows covering a sub-unit leave the district blank
                ulb_districts[lb].add(dcode)
            if _CODE.match(lb) and _CODE.match(v):
                village_ulbs[v].append(lb)
    ulb_district = {lb: (next(iter(ds)) if len(ds) == 1 else "multiple") for lb, ds in ulb_districts.items()}

    rep = reports["pri_local_bodies"]
    pri_parent: dict[str, str] = {}
    pri_rows = []
    for r in rep.rows:
        c = code(r.get("localbodycode", ""))
        if not ok_code(c, rep.dropped):
            continue
        pri_parent[c] = code(r.get("parentlocalbodycode", ""))
        pri_rows.append(r)
    for c in list(vp_district):  # panchayat unions and district panchayats take the district of a child panchayat
        p, seen = pri_parent.get(c, ""), {c}
        while p:
            if p in seen:
                raise ValueError(f"PRI parent codes form a cycle at {p}")
            seen.add(p)
            vp_district.setdefault(p, vp_district[c])
            p = pri_parent.get(p, "")
    for r in pri_rows:
        c = code(r["localbodycode"])
        dcode = vp_district.get(c, "")
        if dcode not in district_of:
            rep.dropped["no district"] += 1
            continue
        entries[f"lgd:pri:{c}"] = {
            "id": f"lgd:pri:{c}", "kind": _kind(r.get("localbodytypename", ""), PRI_KINDS, "pri_local_body"),
            "lgd_code": c,
            "names": names("pri_local_bodies", r.get("localbodynameinenglish", ""), r.get("localbodynameinlocal", "")),
            "parent": parent(dcode, parent_lgd=pri_parent.get(c, "")),
            "type": {"code": r.get("localbodytypecode", ""), "name": r.get("localbodytypename", "")},
            "provenance": prov("pri_local_bodies", "gp_mapping")}

    gaps: list[dict[str, Any]] = []
    rep = reports["urban_local_bodies"]
    several = sorted(c for c, d in ulb_district.items() if d == "multiple")
    if several:
        raise ValueError(f"urban local bodies covering several districts: {several}")
    for r in rep.rows:
        c = code(r.get("localbodycode", ""))
        if not ok_code(c, rep.dropped):
            continue
        tname = r.get("localbodytypename", "")
        dcode: str | None = ulb_district.get(c)
        if dcode is not None and dcode not in district_of:
            raise ValueError(f"urban local body {c} is covered by district {dcode}, not one of the 38")
        if dcode is None:  # districts come from the coverage report only, never from names
            gaps.append({"id": f"lgd:ulb:{c}", "lgd_code": c, "name": r.get("localbodynameinenglish", ""),
                         "type": tname, "gap": "no district: the body has no rows in the coverage report",
                         "effect": "jurisdiction_check not_available; routing goes to review"})
        entries[f"lgd:ulb:{c}"] = {
            "id": f"lgd:ulb:{c}", "kind": _kind(tname, ULB_KINDS, "urban_local_body"), "lgd_code": c,
            "names": names("urban_local_bodies", r.get("localbodynameinenglish", ""), r.get("localbodynameinlocal", "")),
            "parent": parent(dcode), "type": {"code": r.get("localbodytypecode", ""), "name": tname},
            "provenance": prov("urban_local_bodies", *coverage)}

    bodies = {e["lgd_code"] for eid, e in entries.items() if eid.startswith(("lgd:pri:", "lgd:ulb:"))}
    rep = reports["villages"]
    for r in villages:
        c, dcode = code(r.get("villagecode", "")), code(r.get("districtcode", ""))
        if not ok_code(c, rep.dropped):
            continue
        if dcode not in district_of:
            rep.dropped["no district"] += 1
            continue
        local = sorted({lb for lb in village_gps.get(c, []) + village_ulbs.get(c, []) if lb in bodies})
        entries[f"lgd:village:{c}"] = {
            "id": f"lgd:village:{c}", "kind": "village", "lgd_code": c,
            "names": names("villages", r.get("villagenameinenglish", ""), r.get("villagenameinlocal", "")),
            "parent": parent(dcode, subdistrict_lgd=code(r.get("subdistrictcode", "")), local_bodies_lgd=local),
            "status": r.get("villagestatus", ""),
            "provenance": prov("villages", "gp_mapping", *[n for n in coverage if n == "ulb_coverage"])}

    crosscheck = block_crosscheck(reports, village_gps, pri_parent) if "block_villages" in reports else {}
    joins = join_research(entries.values(), research_bodies, reviewed or {}, not_local_bodies)
    counts = {
        "kinds": dict(sorted(Counter(e["kind"] for e in entries.values()).items())),
        "reports": {n: {"rows": len(r.rows), "dropped": dict(r.dropped)} for n, r in sorted(reports.items())},
        "local_name_not_tamil": dict(tamil_dropped),
        "village_status": dict(sorted(Counter(e["status"] for e in entries.values() if e["kind"] == "village").items())),
        "villages_in_several_local_bodies": sum(
            1 for e in entries.values() if e["kind"] == "village" and len(e["parent"].get("local_bodies_lgd", [])) > 1),
    }
    return Built(sorted(entries.values(), key=lambda e: e["id"]), joins, counts, gaps, crosscheck)


def block_crosscheck(reports: Mapping[str, Report], village_gps: Mapping[str, list[str]],
                     pri_parent: Mapping[str, str]) -> dict[str, Any]:
    """Village -> block (block report) against village -> panchayat -> panchayat union (the hierarchy).

    Routing takes the union from the hierarchy. The block report is a cross-check only: each block's
    union is the one most of its villages' panchayats belong to, and a village whose union differs is
    a mismatch that goes to review.
    """
    block_of: dict[str, str] = {}
    for r in reports["block_villages"].rows:
        v, b = code(r.get("villagecode", "")), code(r.get("blockcode", ""))
        if _CODE.match(v) and _CODE.match(b):
            block_of[v] = b
    unions_of_block: dict[str, Counter[str]] = defaultdict(Counter)
    for v, b in block_of.items():
        for gp in village_gps.get(v, []):
            if pri_parent.get(gp):
                unions_of_block[b][pri_parent[gp]] += 1
    majority = {b: c.most_common(1)[0][0] for b, c in unions_of_block.items()}
    mismatch = {}
    for v, b in sorted(block_of.items()):
        unions = sorted({pri_parent[gp] for gp in village_gps.get(v, []) if pri_parent.get(gp)})
        if unions and b in majority and majority[b] not in unions:
            mismatch[v] = {"block_lgd": b, "unions_from_hierarchy": unions, "block_majority_union": majority[b]}
    villages = {code(r.get("villagecode", "")) for r in reports["villages"].rows}
    return {
        "rule": "the union comes from each panchayat's parent; the block report is a cross-check only",
        "village_union_mismatch": mismatch,
        "open": {
            "villages_not_in_block_report": {
                "count": len(villages - set(block_of)),
                "note": "urban status unconfirmed: the ULB ward-coverage report has no village codes",
                "villages": sorted(villages - set(block_of)),
            },
            "multi_union_blocks": {
                "count": sum(1 for c in unions_of_block.values() if len(c) > 1),
                "blocks": {b: dict(c.most_common()) for b, c in sorted(unions_of_block.items()) if len(c) > 1},
            },
            "villages_without_panchayat": {
                "count": sum(1 for v in block_of if not village_gps.get(v)),
                "note": "in the block report but with no gram panchayat in the village-to-panchayat mapping",
                "villages": sorted(v for v in block_of if not village_gps.get(v)),
            },
        },
    }


RESEARCH_KIND = {"gcc": "corporation", "corporation": "corporation", "municipality": "municipality"}


def join_research(entries: Iterable[Mapping[str, Any]], bodies: list[dict[str, Any]],
                  reviewed: Mapping[str, Mapping[str, Any]] | None = None,
                  not_local_bodies: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Research local bodies (department, place_name, district, level) -> one LGD urban local body each.

    The LGD side's district comes from the coverage report. A join needs the same district, a matching
    kind, and the place name's key among the LGD name's words. Anything else is never guessed: it goes
    to `review` with the nearest LGD candidates, and reports no jurisdiction check until a reviewer's
    confirmed pair (`reviewed`, with reviewer and date) joins it.
    """
    from difflib import SequenceMatcher

    entries = list(entries)
    ulbs: dict[str | None, list[Mapping[str, Any]]] = defaultdict(list)
    by_code = {}
    for e in entries:
        if e["id"].startswith("lgd:ulb:"):
            ulbs[e["parent"]["district"]].append(e)
            by_code[e["lgd_code"]] = e

    def en_name(e: Mapping[str, Any]) -> str:
        return next((n["text"] for n in e["names"]["official"] if n["lang"] == "en"), "")

    not_local = dict(not_local_bodies or {})
    for dept, mark in not_local.items():
        if dept in (reviewed or {}):
            raise ValueError(f"{dept!r} is marked not a local body and also has a reviewed join")
        if not mark.get("reviewer") or not mark.get("reviewed_on"):
            raise ValueError(f"not-a-local-body mark for {dept!r} needs a reviewer and reviewed_on")
    joined: dict[str, dict[str, Any]] = {}
    review: dict[str, dict[str, Any]] = {}
    for b in bodies:
        dept = b["department"]
        if dept in not_local:  # never joined, never sent to review
            continue
        pair = (reviewed or {}).get(dept)
        if pair:
            if pair.get("lgd_code") not in by_code or not pair.get("reviewer") or not pair.get("reviewed_on"):
                raise ValueError(f"reviewed join for {dept!r} needs a known lgd_code, reviewer, and reviewed_on")
            joined[dept] = {"lgd_code": pair["lgd_code"], "id": by_code[pair["lgd_code"]]["id"], "method": "reviewed",
                            "reviewer": pair["reviewer"], "reviewed_on": pair["reviewed_on"],
                            **{k: pair[k] for k in ("confirms", "open_conflicts", "research_correction") if k in pair}}
            continue
        want = RESEARCH_KIND.get(b["level"])
        place = phonetic_key(b["place_name"] or "")
        cands = [e for e in ulbs.get(b["district"], [])
                 if e["kind"] == want and place and place in phonetic_key(en_name(e)).split()]
        if len(cands) == 1:
            joined[dept] = {"lgd_code": cands[0]["lgd_code"], "id": cands[0]["id"],
                            "method": "district + kind + place-name key"}
            continue
        target = phonetic_key(b["place_name"] or dept)
        near = sorted(ulbs.get(b["district"], []),
                      key=lambda e: -SequenceMatcher(None, target, phonetic_key(en_name(e))).ratio())[:3]
        review[dept] = {
            "research": {"place_name": b["place_name"], "district": b["district"], "level": b["level"]},
            "reason": f"{len(cands)} candidates by district, kind, and place-name key",
            "nearest": [{"lgd_code": e["lgd_code"], "name": en_name(e), "kind": e["kind"],
                         "similarity": round(SequenceMatcher(None, target, phonetic_key(en_name(e))).ratio(), 2)}
                        for e in near],
        }
    return {"joined": dict(sorted(joined.items())), "review": dict(sorted(review.items())),
            "not_a_local_body": {k: dict(v) for k, v in sorted(not_local.items())}}


def research_district_mismatches(rows: Iterable[Mapping[str, Any]], joined: Mapping[str, Mapping[str, Any]],
                                 entries: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Research rows whose district differs from their joined LGD body's district, by row ID.

    A report only: nothing here changes a research row. A fix is a reviewed correction (D039, D048).
    """
    district = {e["lgd_code"]: e["parent"].get("district") for e in entries if e["id"].startswith("lgd:ulb:")}
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        j = joined.get(r["department"])
        if j is None or r["district"] == district.get(j["lgd_code"]):
            continue
        out[r["id"]] = {"department": r["department"], "research_district": r["district"],
                        "lgd_code": j["lgd_code"], "lgd_district": district.get(j["lgd_code"])}
    return dict(sorted(out.items()))
