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
    "ulb_wards": (frozenset({"localbodycode", "wardcode"}), frozenset({"villagecode"})),
    "blocks": (frozenset({"blockcode", "blockversion"}), frozenset({"villagecode"})),
    "subdistricts": (frozenset({"subdistrictcode", "subdistrictversion"}), frozenset({"villagecode"})),
    "districts": (frozenset({"districtcode", "districtversion"}),
                  frozenset({"subdistrictcode", "blockcode", "villagecode", "localbodycode"})),
}
REQUIRED_REPORTS = ("districts", "pri_local_bodies", "urban_local_bodies", "villages", "gp_mapping", "ulb_coverage")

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
    dropped: Counter[str] = field(default_factory=Counter)


def identify(headers: Iterable[str]) -> str | None:
    hs = {norm_header(h) for h in headers}
    matches = [name for name, (need, never) in SIGNATURES.items() if need <= hs and not (never & hs)]
    if len(matches) > 1:
        raise ValueError(f"header matches several LGD reports: {matches}")
    return matches[0] if matches else None


def _grid(path: Path, data: bytes) -> tuple[tuple[str, ...], list[str], list[list[str]]]:
    """(title rows, header, data rows) from SpreadsheetML or CSV, chosen by the file's first bytes."""
    if data.lstrip()[:5] == b"<?xml":
        from .spreadsheetml import read_table  # defusedxml is a dev dependency: import it only here

        t = read_table(path)
        return t.title, list(t.header), [list(r) for r in t.rows]
    if path.suffix.lower() in (".xls", ".xml"):  # BIFF or HTML under an .xls name is not read as CSV
        raise ValueError(f"{path.name}: not SpreadsheetML XML; its first bytes are {data[:8]!r}")
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))
    for i, row in enumerate(rows[:20]):
        if identify(row):
            return tuple(" ".join(c for c in r if c) for r in rows[:i]), row, rows[i + 1 :]
    return (), [], []


def read_report(path: Path) -> Report | None:
    """Parse one download; None when no header matches a known report."""
    data = path.read_bytes()
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"{path.name}: {len(data)} bytes is over the {MAX_FILE_BYTES} limit")
    title, header, body = _grid(path, data)
    name = identify(header) if header else None
    if name is None:
        return None
    states = {m.group(1) for t in title for m in _STATE_IN_TITLE.finditer(t)}
    if states and states != {STATE_CODE}:
        raise ValueError(f"{path.name}: the title names state code {sorted(states)}, not {STATE_CODE}")
    keys = [norm_header(h) for h in header]
    report = Report(name, path, hashlib.sha256(data).hexdigest(), len(data), [], title)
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


def read_raw_dir(raw_dir: Path) -> dict[str, Report]:
    reports: dict[str, Report] = {}
    for p in sorted(raw_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in (".csv", ".xls", ".xml"):
            continue
        r = read_report(p)
        if r is None:
            continue
        if r.name in reports:
            raise ValueError(f"two files are the {r.name} report: {reports[r.name].path.name}, {p.name}")
        reports[r.name] = r
    missing = [n for n in REQUIRED_REPORTS if n not in reports]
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


def build(reports: Mapping[str, Report], retrieved_on: str, districts: list[dict[str, Any]],
          research_bodies: list[dict[str, Any]], district_labels_ta: Mapping[str, str]) -> Built:
    """Entries for districts, sub-districts, blocks, PRI and urban local bodies, and villages."""

    def prov(*names: str) -> list[dict[str, str]]:
        return [{"source": "lgd", "report": n, "url": SOURCE_URL, "file_sha256": reports[n].sha256,
                 "retrieved_on": retrieved_on, "licence": LICENCE, "licence_url": LICENCE_URL,
                 "attribution": ATTRIBUTION} for n in names]

    tamil_dropped: Counter[str] = Counter()

    def names(report: str, en: str, local: str = "") -> dict[str, Any]:
        official = [{"text": en, "lang": "en", "source": "lgd"}] if en else []
        if local and is_tamil(local):
            official.append({"text": local, "lang": "ta", "source": "lgd"})
        elif local:
            tamil_dropped[report] += 1  # LGD's "(In Local)" column often repeats the English name
        recognition = []
        key = phonetic_key(en)
        if en and key and key != en.casefold():
            recognition.append({"form": key, "rule": "phonetic_key_v1", "derived_from": en})
        return {"official": official, "recognition": recognition}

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
            "pronunciation": None, "provenance": provenance}
    unjoined = sorted(set(gaz) - set(district_of.values()))
    if unjoined:
        raise ValueError(f"LGD districts did not join the 38-district gazetteer: {unjoined}")

    def parent(dcode: str, **more: Any) -> dict[str, Any]:
        p: dict[str, Any] = {"district_lgd": dcode, "district": district_of.get(dcode, "")}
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
                "pronunciation": None, "provenance": prov(rname)}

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
    ulb_district: dict[str, str] = {}
    for r in reports["ulb_coverage"].rows:
        lb, dcode, v = code(r.get("localbodycode", "")), code(r.get("districtcode", "")), code(r.get("villagecode", ""))
        if _CODE.match(lb) and dcode in district_of:
            if ulb_district.setdefault(lb, dcode) != dcode:
                ulb_district[lb] = "multiple"
        if _CODE.match(lb) and _CODE.match(v):
            village_ulbs[v].append(lb)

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
            "pronunciation": None, "provenance": prov("pri_local_bodies", "gp_mapping")}

    rep = reports["urban_local_bodies"]
    for r in rep.rows:
        c = code(r.get("localbodycode", ""))
        if not ok_code(c, rep.dropped):
            continue
        dcode = ulb_district.get(c, "")
        if dcode == "multiple":
            rep.dropped["covers several districts"] += 1
            continue
        if dcode not in district_of:  # districts come from the coverage report only, never from names
            rep.dropped["no district in the coverage report"] += 1
            continue
        tname = r.get("localbodytypename", "")
        entries[f"lgd:ulb:{c}"] = {
            "id": f"lgd:ulb:{c}", "kind": _kind(tname, ULB_KINDS, "urban_local_body"), "lgd_code": c,
            "names": names("urban_local_bodies", r.get("localbodynameinenglish", ""), r.get("localbodynameinlocal", "")),
            "parent": parent(dcode), "type": {"code": r.get("localbodytypecode", ""), "name": tname},
            "pronunciation": None, "provenance": prov("urban_local_bodies", "ulb_coverage")}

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
            "pronunciation": None, "provenance": prov("villages", "gp_mapping", "ulb_coverage")}

    joins = join_research(entries.values(), research_bodies)
    counts = {
        "kinds": dict(sorted(Counter(e["kind"] for e in entries.values()).items())),
        "reports": {n: {"rows": len(r.rows), "dropped": dict(r.dropped)} for n, r in sorted(reports.items())},
        "local_name_not_tamil": dict(tamil_dropped),
        "village_status": dict(sorted(Counter(e["status"] for e in entries.values() if e["kind"] == "village").items())),
        "villages_in_several_local_bodies": sum(
            1 for e in entries.values() if e["kind"] == "village" and len(e["parent"].get("local_bodies_lgd", [])) > 1),
    }
    return Built(sorted(entries.values(), key=lambda e: e["id"]), joins, counts)


RESEARCH_KIND = {"gcc": "corporation", "corporation": "corporation", "municipality": "municipality"}


def join_research(entries: Iterable[Mapping[str, Any]], bodies: list[dict[str, Any]]) -> dict[str, Any]:
    """Research local bodies (department, place_name, district, level) -> one LGD urban local body each.

    The LGD side's district comes from the coverage report. A join needs the same district, a matching
    kind, and the place name's key among the LGD name's words. Zero or several candidates leave the body
    unjoined, and it then reports no jurisdiction check.
    """
    ulbs: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for e in entries:
        if e["id"].startswith("lgd:ulb:"):
            ulbs[e["parent"]["district"]].append(e)
    joined: dict[str, dict[str, str]] = {}
    unjoined: dict[str, str] = {}
    for b in bodies:
        want = RESEARCH_KIND.get(b["level"])
        place = phonetic_key(b["place_name"] or "")
        cands = []
        for e in ulbs.get(b["district"], []):
            en = next((n["text"] for n in e["names"]["official"] if n["lang"] == "en"), "")
            if e["kind"] == want and place and place in phonetic_key(en).split():
                cands.append(e)
        if len(cands) == 1:
            joined[b["department"]] = {"lgd_code": cands[0]["lgd_code"], "id": cands[0]["id"],
                                       "method": "district + kind + place-name key"}
        else:
            unjoined[b["department"]] = f"{len(cands)} candidates"
    return {"joined": dict(sorted(joined.items())), "unjoined": dict(sorted(unjoined.items()))}
