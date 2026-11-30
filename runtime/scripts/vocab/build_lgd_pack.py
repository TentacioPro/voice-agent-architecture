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
)
from voice_runtime.workflow.civic.vocab.pack import write_pack

RUNTIME = Path(__file__).resolve().parents[2]
PACKS = ASSETS / "data" / "vocab" / "lgd_tn"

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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, required=True, help="folder holding the downloaded LGD CSVs")
    ap.add_argument("--retrieved-on", required=True, help="date the CSVs were downloaded, YYYY-MM-DD")
    ap.add_argument("--version", help="pack version (default: the retrieval date)")
    ap.add_argument("--out-root", type=Path, default=PACKS)
    args = ap.parse_args()

    raw = args.raw.resolve()
    if Path.cwd().resolve().is_relative_to(raw):
        sys.exit("run the builder from outside the raw cache folder")
    reports = read_raw_dir(raw)
    districts = json.loads((ASSETS / "data/geo/tn_38_districts.json").read_text("utf-8"))["districts"]
    labels = yaml.safe_load((ASSETS / "config/prompts/civic_prompts.yaml").read_text("utf-8"))["labels"]["districts"]
    built = build(reports, args.retrieved_on, districts, research_bodies(), labels)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=RUNTIME, capture_output=True, text=True).stdout.strip()
    version = args.version or args.retrieved_on
    manifest = {
        "name": "lgd_tn",
        "version": version,
        "status": "candidate: not pinned to any agent until its paired checks pass (D046, D048)",
        "licence": {"id": LICENCE, "url": LICENCE_URL, "attribution": ATTRIBUTION,
                    "terms": "reproduce accurately, not in a derogatory manner, and acknowledge the source"},
        "sources": [
            {"report": r.name, "file": r.path.name, "url": SOURCE_URL, "sha256": r.sha256, "bytes": r.bytes,
             "retrieved_on": args.retrieved_on, "state_code": "33", "rows_kept": len(r.rows),
             "rows_dropped": dict(r.dropped)}
            for r in sorted(reports.values(), key=lambda r: r.name)
        ],
        "transforms": TRANSFORMS,
        "builder": {"script": "scripts/vocab/build_lgd_pack.py", "commit": commit},
        "counts": built.counts,
        "joins": {"joined": len(built.joins["joined"]), "unjoined": len(built.joins["unjoined"])},
    }
    out = write_pack(args.out_root / version, built.entries, manifest, {"joins.json": built.joins})
    print(json.dumps({"out": str(out), "kinds": built.counts["kinds"], "joins": manifest["joins"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
