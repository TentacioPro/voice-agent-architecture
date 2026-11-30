"""Import the Tamil Nadu research data from NammaKural as versioned Layer 3 data (D039).

Reads each pinned file with `git show <commit>:<path>` (the source repository is never changed),
checks its sha256, applies the normalizations listed in TRANSFORMS, and writes the result with a
provenance manifest. Re-running it on the same commits produces identical files.

    uv run python scripts/import_tn_research.py --repo D:/NammaKural
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO_URL = "https://github.com/TentacioPro/NammaKural"
BRANCH = "voice/grievance-e2e-flow-v1"
IMPORTED_ON = "2026-11-30"
VERSION = "2026-11-29"
OUT = Path(__file__).resolve().parents[1] / "src/voice_runtime/workflow/civic/assets/data/tn_research" / VERSION

SOURCES = {
    "intent_routing.json": (
        "b532d8c25347f326cd9f2a57e1210137c35e52f7",
        "docs/research/2026-11-29-tn-intent-routing-draft.json",
        "d371e6d585003f769060f383468648d7266340707a4272651b927cec083169b2",
    ),
    "channels.json": (
        "d6a7928f0300770f8b6e7f8e3b58b78750598d58",
        "docs/research/2026-11-29-tn-channels-draft.json",
        "0bbb370f35774df7cf28b4b024686b33d42f81e77d68dbb75515f6bcb1e82b75",
    ),
}

# The directory's 47 district spellings mapped onto the 38 names in geo/tn_38_districts.json.
DISTRICT_NAMES = {
    "Kanyakumari": "Kanniyakumari",
    "Sivagangai": "Sivaganga",
    "Thiruvannamalai": "Tiruvannamalai",
    "Thiruvarur": "Tiruvarur",
    "Thuthookudi": "Thoothukudi",
    "Trichy": "Tiruchirappalli",
    "Tiruppattur": "Tirupathur",  # Ambur, Jolarpet, Tirupathur, Vaniyambadi: all Tirupathur district
    "Villuppuram": "Viluppuram",
    "The Nilgiris": "Nilgiris",
    "Theni-Allinagaram": "Theni",  # a municipality's name; all 6 rows are Theni district municipalities
}

# Channel contracts that belong to one local body only.
CONTRACT_SCOPE = {
    "gcc_": "Greater Chennai Corporation",
    "cmwssb_": "Greater Chennai Corporation",
    "ccmc_": "Coimbatore City Municipal Corporation",
}

# Route channel id -> directory row, so a route acts only through a confirmed, sourced row.
# "district:" resolves to the caller's district at routing time. None means no directory row exists;
# the contract alone is the source, and the agent can only tell the caller about it.
CROSSWALK: dict[str, str | None] = {
    "gcc_pgrs": "corp-chennai-pgrs",
    "gcc_1913": "corp-chennai-1913",
    "gcc_whatsapp": "corp-chennai-whatsapp-1",
    "ccmc_grievance": "corp-coimbatore-portal-3",
    "ccmc_whatsapp": "corp-coimbatore-whatsapp-1",
    "cm_helpline_1100": "state-cm-helpline-1100",
    "cmwssb_gms": "corp-chennai-cmwssb-web",
    "cmwssb_1916": "corp-chennai-cmwssb",
    "cmwssb_whatsapp": "corp-chennai-cmwssb-wa",
    "twad_punal": "state-twad-web",
    "tnpdcl_minnagam": "state-tnpdcl-minnagam",
    "tnpdcl_ccms": "state-tnpdcl-ccms",
    "tnpdcl_cgrf": "state-tnpdcl-cgrf",
    "tnpds": "state-tnpds-web",
    "tnpds_1967": "state-tnpds-1967",
    "tnpcb_olgprs": "state-tnpcb-olgprs",
    "tnpcb_email": "state-tnpcb-email",
    "namma_saalai": "state-highways-nammasaalai",
    "mtc_149": "corp-chennai-mtc-149",
    "tnstc_email": "state-tnstc-email",
    "emergency_1070": "state-disaster-1070",
    "emergency_1077": "state-disaster-1077",
    "district_gdp": "district:monday-gdp",
    "cpgrams": "central-cpgrams",
    "nhai_1033": None,
    "mtc_whatsapp": None,
    "emergency_112_if_injury": None,
}
CONTRACT_ONLY_AGENT_USE = {"nhai_1033": "tell_citizen", "mtc_whatsapp": "tell_citizen"}

# Slot renames and the slots that identify the premises or record (asked before landmark detail).
SLOT_RENAMES = {"sc_number": "service_connection_number", "nearest_sc_number": "nearest_service_connection_number"}
IDENTIFIER_SLOTS = {"service_connection_number", "consumer_no", "shop_identity", "bus_or_route_no", "site_identity"}

LOCAL_BODY_PREFIXES = (
    "GCC", "Corporation", "Municipal", "Municipality", "Town Panchayat", "Village Panchayat", "Panchayat",
    "Sanitary Inspector", "Town Planning Officer", "Revenue (Tahsildar)", "Health Dept / PHC", "District EOC",
)

TRANSFORMS = {
    "intent_routing.json": [
        "department '(UNCONFIRMED)' markers removed and recorded as confirmed: false",
        "route channels parsed into {contract_id, category, note}; contract scope recorded for gcc_, cmwssb_, ccmc_",
        "route owner recorded: local_body when the department names the local body, else agency",
        "road_damage_pothole routes split into local, state_highway (namma_saalai) and national_highway (nhai_1033)",
        "ask slots renamed: " + ", ".join(f"{a}->{b}" for a, b in SLOT_RENAMES.items()),
        "ask slots marked identifier: " + ", ".join(sorted(IDENTIFIER_SLOTS)),
        "contract field required null recorded as 'unknown'",
        "contract confirmed: false when its verified note says NOT or UNCONFIRMED",
        "crosswalk from route channel ids to directory rows recorded per contract",
    ],
    "channels.json": [
        "district normalized to the 38 names; original kept in district_raw: "
        + "; ".join(f"{a}->{b}" for a, b in DISTRICT_NAMES.items()),
        "review: true when confirmed is false or the source page is another district's nic.in site",
        "place_name derived for corporation and municipality rows from the department name",
    ],
}


def git_show(repo: Path, commit: str, path: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], check=True, capture_output=True).stdout


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def parse_channel(raw: str) -> dict[str, Any]:
    m = re.fullmatch(r"(?P<id>[a-z0-9_]+)(?::(?P<cat>[^()]+?))?\s*(?:\((?P<note>[^)]*)\))?", raw.strip())
    if not m:
        raise ValueError(f"unparsed channel {raw!r}")
    cid = m.group("id")
    scope = next((lb for p, lb in CONTRACT_SCOPE.items() if cid.startswith(p)), None)
    return {"contract_id": cid, "category": (m.group("cat") or "").strip() or None, "note": m.group("note"), "scope": scope}


def owner_of(department: str) -> str:
    return "local_body" if department.startswith(LOCAL_BODY_PREFIXES) else "agency"


def normalize_route(route: dict[str, Any]) -> dict[str, Any]:
    dept = route["department"]
    confirmed = "UNCONFIRMED" not in dept
    dept = re.sub(r"\s*\(UNCONFIRMED\)", "", dept).strip()
    return {
        "area_type": route["area_type"],
        "department": dept,
        "owner": owner_of(dept),
        "confirmed": confirmed,
        "road_class": None,
        "channels": [parse_channel(c) for c in route["channels"]],
    }


def split_road_route(route: dict[str, Any]) -> list[dict[str, Any]]:
    local, _sh, _nh = (s.strip() for s in route["department"].split("|"))
    by_class: dict[str, list[dict[str, Any]]] = {"local": [], "state_highway": [], "national_highway": []}
    for c in route["channels"]:
        cls = {"namma_saalai": "state_highway", "nhai_1033": "national_highway"}.get(c["contract_id"], "local")
        by_class[cls].append(c)
    names = {"local": local, "state_highway": "TN Highways (SH)", "national_highway": "NHAI (NH)"}
    out = []
    for cls, chans in by_class.items():
        dept = names[cls]
        out.append({**route, "department": dept, "owner": owner_of(dept), "road_class": cls, "channels": chans})
    return out


def normalize_intents(src: dict[str, Any]) -> dict[str, Any]:
    intents = []
    for it in src["intents"]:
        routes = []
        for r in it["routes"]:
            nr = normalize_route(r)
            routes.extend(split_road_route(nr) if it["intent"] == "road_damage_pothole" else [nr])
        ask = []
        for a in it["ask"]:
            slot = SLOT_RENAMES.get(a["slot"], a["slot"])
            ask.append({**a, "slot": slot, "identifier": slot in IDENTIFIER_SLOTS})
        intents.append(
            {
                "intent": it["intent"],
                "keywords": it["keywords_ta_en"],
                "p0": it["p0"],
                "p0_if": it.get("p0_if"),
                "routes": routes,
                "ask": ask,
            }
        )
    contracts = []
    for c in src["channel_contracts"]:
        verified = c.get("verified") or ""
        contracts.append(
            {
                "channel_id": c["channel_id"],
                "verified": verified,
                "confirmed": not re.search(r"\bNOT\b|UNCONFIRMED", verified),
                "fields": [{**f, "required": "unknown" if f.get("required") is None else f["required"]} for f in c["fields"]],
            }
        )
    return {
        "schema_version": src["schema_version"],
        "reviewed_on": src["reviewed_on"],
        "note": src["note"],
        "intents": intents,
        "channel_contracts": contracts,
        "crosswalk": CROSSWALK,
        "contract_only_agent_use": CONTRACT_ONLY_AGENT_USE,
    }


def place_name(row: dict[str, Any]) -> str | None:
    if row["level"] not in ("corporation", "municipality"):
        return None
    m = re.match(r"(.+?)\s+(?:City Municipal Corporation|Municipal Corporation|Corporation|Municipality)\b", row["department"])
    return m.group(1).strip() if m else None


def other_district_site(row: dict[str, Any], district: str | None) -> bool:
    m = re.match(r"https?://(?:www\.)?([a-z]+)\.nic\.in", row["source_url"])
    own = re.sub(r"[^a-z]", "", (district or "").lower())
    return bool(m and district and m.group(1)[:5] != own[:5] and own[:5] not in m.group(1))


def normalize_channels(src: list[dict[str, Any]], canonical: set[str]) -> dict[str, Any]:
    rows = []
    for r in src:
        raw = r["district"]
        district = DISTRICT_NAMES.get(raw, raw) if raw else None
        if district is not None and district not in canonical:
            raise ValueError(f"unmapped district {raw!r}")
        reasons = []
        if not r["confirmed"]:
            reasons.append("unconfirmed")
        if other_district_site(r, district):
            reasons.append("source_mismatch")
        rows.append(
            {**r, "district": district, "district_raw": raw, "place_name": place_name(r), "review": bool(reasons), "review_reasons": reasons}
        )
    return {"version": VERSION, "channels": rows}


def dump(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, required=True, help="local clone of NammaKural (read only)")
    args = ap.parse_args()

    canonical = {d["name"] for d in json.loads((OUT.parents[1] / "geo/tn_38_districts.json").read_text("utf-8"))["districts"]}
    raw: dict[str, bytes] = {}
    for name, (commit, path, want) in SOURCES.items():
        raw[name] = git_show(args.repo, commit, path)
        if sha256(raw[name]) != want:
            raise SystemExit(f"{name}: source sha256 changed at {commit}:{path}")

    intents = json.loads(raw["intent_routing.json"])
    channels_src = json.loads(raw["channels.json"])
    channels = normalize_channels(channels_src, canonical)
    ids = {c["id"] for c in channels["channels"]}
    missing = [v for v in CROSSWALK.values() if v and not v.startswith("district:") and v not in ids]
    if missing:
        raise SystemExit(f"crosswalk names unknown rows: {missing}")

    outputs = {"intent_routing.json": dump(normalize_intents(intents)), "channels.json": dump(channels)}
    checked = {"intent_routing.json": intents["reviewed_on"], "channels.json": max(r["checked_on"] for r in channels_src)}
    OUT.mkdir(parents=True, exist_ok=True)
    files = []
    for name, data in outputs.items():
        (OUT / name).write_bytes(data)
        commit, path, src_sha = SOURCES[name]
        files.append(
            {
                "file": name,
                "repo": REPO_URL,
                "branch": BRANCH,
                "commit": commit,
                "path": path,
                "source_sha256": src_sha,
                "checked_on": checked[name],
                "imported_on": IMPORTED_ON,
                "owner": "directory owner (D025); draft until reviewed",
                "transforms": TRANSFORMS[name],
                "output_sha256": sha256(data),
            }
        )
    manifest = {
        "version": VERSION,
        "status": "draft: unconfirmed routes and channels go to review and are never acted on (D039)",
        "known_gaps": ["no official LGD jurisdiction codes; routing reports jurisdiction_check='not_available'"],
        "files": files,
    }
    (OUT / "MANIFEST.json").write_bytes(dump(manifest))
    print(f"wrote {len(files)} files and MANIFEST.json to {OUT}")


if __name__ == "__main__":
    main()
