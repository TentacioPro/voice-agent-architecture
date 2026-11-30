"""Add Aksharantar Tamil-script aliases for the research gazetteer's localities to an LGD pack (D048).

The district file's localities (Latin-script sub-areas such as Coimbatore's Peelamedu) get aliases by the
same rule as LGD places, written as `locality_aliases.json` in a new pack version. They are candidate
vocabulary, so they change routing only when the pack is passed in (D046). Run from `runtime/`:

    uv run python -I scripts/vocab/add_locality_aliases.py \
        --raw .vocab-cache/aksharantar/2026-11-30/raw --version 2026-11-30.3
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from voice_runtime.workflow.civic.research import ASSETS, district_localities
from voice_runtime.workflow.civic.vocab.aksharantar import RULE, locality_aliases, read_pairs
from voice_runtime.workflow.civic.vocab.pack import changes_markdown, load_pack, write_pack

RUNTIME = Path(__file__).resolve().parents[2]
PACKS = ASSETS / "data" / "vocab" / "lgd_tn"
FILES = ("tam_train.json", "tam_valid.json", "tam_test.json")
DATASET = "ai4bharat/Aksharantar"
REVISION = "e418c1fc928d9f5393af33268472cf20c1891be8"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, required=True, help="the extracted Aksharantar folder")
    ap.add_argument("--version", required=True)
    ap.add_argument("--base", type=Path, help="the pack version to add to (default: the newest)")
    ap.add_argument("--out-root", type=Path, default=PACKS)
    args = ap.parse_args()

    raw = args.raw.resolve()
    if Path.cwd().resolve().is_relative_to(raw):
        sys.exit("run from outside the raw cache folder")
    receipt = json.loads((raw.parent / "RECEIPT.json").read_text("utf-8"))
    base = load_pack(args.base or max((d for d in args.out_root.iterdir() if d.is_dir()), key=lambda d: d.name))
    if args.version <= base.version:
        sys.exit(f"version {args.version} must sort after the base {base.version}")
    districts = json.loads((ASSETS / "data/geo/tn_38_districts.json").read_text("utf-8"))["districts"]
    locs = district_localities(districts)
    wanted = {w for _, name in locs for w in name.casefold().split()}
    pairs, dropped = read_pairs([raw / f for f in FILES], wanted, base.entries)
    meta = {"dataset": DATASET, "revision": REVISION, "file": receipt["download"]["file"],
            "retrieved_on": receipt["retrieved_at"][:10]}
    doc, prov = locality_aliases(locs, pairs, base.entries, meta)

    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=RUNTIME, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(
        ["git", "status", "--porcelain", "--", "scripts/vocab", "src/voice_runtime/workflow/civic/vocab",
         "src/voice_runtime/workflow/civic/research.py"], cwd=RUNTIME, capture_output=True, text=True).stdout.strip())
    with_aliases = [x for x in doc["localities"] if x["aliases"]]
    ambiguous = sum(1 for x in doc["localities"] for a in x["aliases"] if a.get("ambiguous_with"))
    report = {"localities": len(locs), "with_aliases": len(with_aliases),
              "aliases": sum(len(x["aliases"]) for x in doc["localities"]), "ambiguous_aliases": ambiguous,
              "pairs_read": len(pairs), "pairs_by_source": dict(sorted(Counter(p.source for p in pairs).items())),
              "dropped": dict(sorted(dropped.items())),
              "without_aliases": sorted(f"{d}:{n}" for d, n in locs if not any(
                  x["district"] == d and x["name"] == n and x["aliases"] for x in doc["localities"]))}

    manifest = {k: v for k, v in base.manifest.items() if k not in ("entries", "files", "docs", "provenance")}
    manifest["version"] = args.version
    manifest["transforms"] = [*base.manifest["transforms"],
                              f"district-file localities (Latin sub-areas) given Aksharantar aliases by {RULE}, "
                              "written to locality_aliases.json; each lists the LGD places and localities it also "
                              "lands on under ambiguous_with"]
    manifest["locality_aliases"] = report
    manifest["base"] = {"pack": base.ref, "builder": base.manifest.get("builder")}
    manifest["builder"] = {"script": "scripts/vocab/add_locality_aliases.py", "commit": commit, "dirty": dirty}
    section = ["", "## Locality aliases", "",
               f"Rule `{RULE}`. {report['aliases']} aliases on {report['with_aliases']} of {report['localities']} "
               f"district-file localities; {ambiguous} also land on other places and route as ambiguous.", "",
               f"Without an alias: {', '.join(report['without_aliases']) or 'none'}."]
    docs = {"CHANGES.md": changes_markdown(base.name, args.version, list(base.entries), base) + "\n".join(section) + "\n"}
    out = write_pack(args.out_root / args.version, base.entries, manifest,
                     {**base.extras, "locality_aliases.json": doc}, compress=True,
                     provenance={**base.manifest["provenance"], **prov}, docs=docs)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"out": str(out), **report}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
