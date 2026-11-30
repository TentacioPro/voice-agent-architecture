"""Build the candidate Tamil Nadu LGD pack from official LGD CSVs (D048).

The raw CSVs are untrusted data downloaded by hand (the LGD site has a captcha). Run from `runtime/`,
never from inside the cache folder, with an isolated interpreter:

    uv run python -I scripts/vocab/build_lgd_pack.py --raw .vocab-cache/lgd/2026-11-30/raw --retrieved-on 2026-11-30

The pack is written as `status: candidate`. Nothing pins it to an agent; a session uses it only
when it is passed in explicitly (D046).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

from voice_runtime.workflow.civic.research import ASSETS, load_research
from voice_runtime.workflow.civic.vocab.lgd_build import (
    ATTRIBUTION,
    LICENCE,
    LICENCE_URL,
    SOURCE_URL,
    build,
    read_raw_dir,
    research_district_mismatches,
)
from voice_runtime.workflow.civic.vocab.pack import changes_markdown, load_pack, provenance_by_reference, write_pack

RUNTIME = Path(__file__).resolve().parents[2]
PACKS = ASSETS / "data" / "vocab" / "lgd_tn"
# Research-body joins a reviewer decided by hand: pairs {department: {lgd_code, reviewer, reviewed_on, ...}}
# and not_a_local_body {department: {reviewer, reviewed_on, note}}.
REVIEWED = PACKS / "reviewed_joins.json"

TRANSFORMS = [
    "each download identified by its header row; SpreadsheetML read by vocab/spreadsheetml.py (no DTD, size limits)",
    "a report whose title names a state code other than 33 is refused",
    "fields NFC-normalized, whitespace collapsed, cut at 256 characters; rows with a wrong column count dropped",
    "rows filtered to LGD state code 33 (Tamil Nadu) where the report has a state column",
    "every village kept with its LGD status (Inhabitant, Un-Inhabitant, or Forest); any other status is dropped and counted",
    "an LGD '(In Local)' name becomes an official Tamil name only when it is in Tamil script",
    "Tamil district names from the Layer 3 labels added as official names with their own source",
    "LGD district names mapped onto the 38 names in geo/tn_38_districts.json; the build fails if any is unjoined",
    "village -> every gram panchayat in the village-to-panchayat mapping, plus urban bodies from the coverage report",
    "PRI local bodies take their district from a child gram panchayat; urban ones only from the coverage report",
    "kinds from LGD type names (PRI) or the body's English name (urban): corporation, municipality, town_panchayat",
    "recognition form phonetic_key_v1 added where it differs from the lowercased English name (matching only)",
    "research local bodies joined to one LGD urban local body by district, kind, and place-name key (joins.json)",
    "an urban body with no coverage rows keeps district null and is listed under gaps; it is never joined by name",
    "reader limits raised to 128 MB and 250,000 rows only for the report whose headers match ULB ward coverage",
    "continuation worksheets (Excel's 65,536-row split) joined only when the serial number carries on exactly",
    "the block report is a cross-check only: villages whose union differs from their block's majority union are listed",
    "provenance kept once in the manifest's provenance map and cited by ID; empty fields left out",
    "entries.jsonl gzipped (no name, zero mtime) with both sha256 values and the uncompressed size",
    "research bodies with no exact join listed in join_review.json with their nearest LGD candidates, never joined",
    "reviewed_joins.json pairs (reviewer and date) joined as method 'reviewed', with any open conflicts",
    "reviewed_joins.json not_a_local_body rows never joined and never sent to review",
    "research rows read with tn_research/corrections.json applied",
    "every research row's district compared with its joined LGD body's district; mismatches reported, never fixed",
]


def research_bodies() -> list[dict]:
    router = load_research().router
    bodies = [{"department": "Greater Chennai Corporation", "place_name": "Chennai", "district": "Chennai",
               "level": "gcc"}]
    for dept, rows in sorted(router._local_rows.items()):
        r = rows[0]
        if r["district"] != "Chennai":
            bodies.append({"department": dept, "place_name": r["place_name"], "district": r["district"],
                           "level": r["level"]})
    return bodies


def joins_changes(previous, manifest: dict) -> str:
    """The joins section of CHANGES.md: counts now, and against the previous version when there is one."""
    now = manifest["joins"]
    before = (previous.manifest.get("joins") or {}) if previous is not None else {}
    lines = ["", "## Joins", "", "| Count | Before | Now |", "|---|---|---|"]
    lines += [f"| {k} | {before.get(k, '-')} | {v} |" for k, v in now.items()]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, required=True, action="append",
                    help="a folder of extracted LGD reports; repeat for each download")
    ap.add_argument("--retrieved-on", required=True, help="date the CSVs were downloaded, YYYY-MM-DD")
    ap.add_argument("--version", help="pack version (default: the retrieval date)")
    ap.add_argument("--out-root", type=Path, default=PACKS)
    args = ap.parse_args()

    raws = [r.resolve() for r in args.raw]
    if any(Path.cwd().resolve().is_relative_to(r) for r in raws):
        sys.exit("run the builder from outside the raw cache folders")
    reports = read_raw_dir(raws)
    districts = json.loads((ASSETS / "data/geo/tn_38_districts.json").read_text("utf-8"))["districts"]
    labels = yaml.safe_load((ASSETS / "config/prompts/civic_prompts.yaml").read_text("utf-8"))["labels"]["districts"]
    decided = json.loads(REVIEWED.read_text("utf-8")) if REVIEWED.exists() else {}
    built = build(reports, args.retrieved_on, districts, research_bodies(), labels, decided.get("pairs", {}),
                  decided.get("not_a_local_body", {}))
    rows = [r for rs in load_research().router._local_rows.values() for r in rs]
    mismatches = research_district_mismatches(rows, built.joins["joined"], built.entries)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=RUNTIME, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(  # builder sources that differ from the commit make the recorded commit untrue
        ["git", "status", "--porcelain", "--", "scripts/vocab", "src/voice_runtime/workflow/civic/vocab",
         "src/voice_runtime/workflow/civic/research.py"], cwd=RUNTIME, capture_output=True, text=True).stdout.strip())
    version = args.version or args.retrieved_on
    manifest = {
        "name": "lgd_tn",
        "version": version,
        "status": "candidate: not pinned to any agent until its paired checks pass (D046, D048)",
        "licence": {"id": LICENCE, "url": LICENCE_URL, "attribution": ATTRIBUTION,
                    "terms": "reproduce accurately, not in a derogatory manner, and acknowledge the source"},
        "sources": [
            {"report": r.name, "file": r.path.name, "download": r.path.parent.parent.name, "url": SOURCE_URL,
             "sha256": r.sha256, "bytes": r.bytes, "retrieved_on": args.retrieved_on, "state_code": "33",
             "licence": LICENCE, "attribution": ATTRIBUTION, "rows_kept": len(r.rows),
             "rows_dropped": dict(r.dropped),
             **({"reader_limits_override": r.limits_override} if r.limits_override else {})}
            for r in sorted(reports.values(), key=lambda r: r.name)
        ],
        "gaps": built.gaps,
        "crosscheck": built.crosscheck,
        "transforms": TRANSFORMS,
        "builder": {"script": "scripts/vocab/build_lgd_pack.py", "commit": commit, "dirty": dirty},
        "counts": built.counts,
        "joins": {"joined": len(built.joins["joined"]), "in_review": len(built.joins["review"]),
                  "reviewed": sum(1 for j in built.joins["joined"].values() if j["method"] == "reviewed"),
                  "not_a_local_body": len(built.joins["not_a_local_body"]),
                  "open_conflicts": sum(1 for j in built.joins["joined"].values() if j.get("open_conflicts")),
                  "district_mismatch": len(mismatches)},
    }
    previous = sorted(d for d in args.out_root.iterdir() if d.is_dir() and d.name < version) if args.out_root.exists() else []
    prev_pack = load_pack(previous[-1]) if previous else None
    entries, provenance = provenance_by_reference(built.entries)
    joins = {"joined": built.joins["joined"], "not_a_local_body": built.joins["not_a_local_body"],
             "district_mismatch": mismatches}
    extras = {"joins.json": joins, "join_review.json": built.joins["review"]}
    docs = {"CHANGES.md": changes_markdown("lgd_tn", version, entries, prev_pack) + joins_changes(prev_pack, manifest)}
    out = write_pack(args.out_root / version, entries, manifest, extras, compress=True, provenance=provenance, docs=docs)
    print(json.dumps({"out": str(out), "kinds": built.counts["kinds"], "joins": manifest["joins"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
