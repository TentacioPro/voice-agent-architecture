"""Add Tamil-script recognition aliases from AI4Bharat Aksharantar to an LGD pack, as a new version (D048).

The pairs are untrusted data, extracted by safe_unzip.py into the vocabulary cache with a RECEIPT.json.
Run from `runtime/`, never from inside the cache folder, with an isolated interpreter:

    uv run python -I scripts/vocab/add_aksharantar_aliases.py \
        --raw .vocab-cache/aksharantar/2026-11-30/raw --version 2026-11-30.2

The base is the newest existing pack version unless `--base` names one. The new version keeps the base's
entries, joins, and provenance, adds aliases to `names.recognition` only, and stays `candidate`.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from voice_runtime.workflow.civic.research import ASSETS
from voice_runtime.workflow.civic.vocab.aksharantar import (
    LICENCES,
    RULE,
    add_aliases,
    place_tokens,
    read_pairs,
)
from voice_runtime.workflow.civic.vocab.pack import changes_markdown, load_pack, write_pack

RUNTIME = Path(__file__).resolve().parents[2]
PACKS = ASSETS / "data" / "vocab" / "lgd_tn"
FILES = ("tam_train.json", "tam_valid.json", "tam_test.json")
DATASET = "ai4bharat/Aksharantar"
REVISION = "e418c1fc928d9f5393af33268472cf20c1891be8"

TRANSFORMS = [
    f"Aksharantar pairs read only when the romanized word is a word of an LGD place's English official name ({RULE})",
    "each pair's source mapped to its licence from the dataset card; Dakshina and unknown sources dropped and counted",
    "a native word must be one Tamil-script word; lines over 4,096 characters dropped",
    "a pair whose Tamil word LGD gives as the official Tamil of other English words only is dropped (voicing folded)",
    "a name gets an alias only when every word has a pair: up to 3 spellings per word, 4 aliases per name",
    "an alias whose key equals the entry's official name or an existing alias is skipped",
    "aliases added to names.recognition only, each citing its pairs and their sources; official names unchanged",
    "an alias whose key lands on two or more different places records them under ambiguous_with",
]


def aliases_section(report: dict) -> str:
    c = report["collisions"]
    lines = ["", "## Aksharantar aliases", "",
             f"Rule `{RULE}`. {report['aliases']} aliases on {report['places_with_new_alias']} places, "
             f"{report['places_with_first_tamil_form']} of them with no Tamil-script name before.", "",
             "| Pair source | Pairs read | Licence |", "|---|---|---|"]
    lines += [f"| {s} | {n} | {LICENCES[s]} |" for s, n in report["pairs_by_source"].items()]
    lines += ["", f"Pairs dropped: {json.dumps(report['dropped'], ensure_ascii=False)}.", "",
              f"Name keys on two or more places: {c['before']} before, {c['after']} after "
              f"({len(c['new_keys'])} new keys, {len(c['grown_keys'])} keys with more places). "
              f"{len(c['cross_name_keys'])} of the new or grown keys join places with different English names; "
              "the rest repeat in Tamil script a name the places already share."]
    if c["cross_name_keys"]:
        lines += ["", "Keys joining differently named places, first 10:", ""]
        lines += [f"- {k}: {', '.join(v)}" for k, v in list(c["cross_name_keys"].items())[:10]]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw", type=Path, required=True, help="the extracted Aksharantar folder")
    ap.add_argument("--version", required=True, help="the new pack version")
    ap.add_argument("--base", type=Path, help="the pack version to add to (default: the newest)")
    ap.add_argument("--out-root", type=Path, default=PACKS)
    args = ap.parse_args()

    raw = args.raw.resolve()
    if Path.cwd().resolve().is_relative_to(raw):
        sys.exit("run from outside the raw cache folder")
    receipt = json.loads((raw.parent / "RECEIPT.json").read_text("utf-8"))
    base_dir = args.base or max((d for d in args.out_root.iterdir() if d.is_dir()), key=lambda d: d.name)
    base = load_pack(base_dir)
    if args.version <= base.version:
        sys.exit(f"version {args.version} must sort after the base {base.version}")

    pairs, dropped = read_pairs([raw / f for f in FILES], place_tokens(base.entries), base.entries)
    retrieved_on = receipt["retrieved_at"][:10]
    meta = {"dataset": DATASET, "revision": REVISION, "file": receipt["download"]["file"], "retrieved_on": retrieved_on}
    entries, prov, report = add_aliases(base.entries, pairs, meta)
    report["dropped"] = dict(sorted(dropped.items()))

    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=RUNTIME, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(
        ["git", "status", "--porcelain", "--", "scripts/vocab", "src/voice_runtime/workflow/civic/vocab"],
        cwd=RUNTIME, capture_output=True, text=True).stdout.strip())
    manifest = {k: v for k, v in base.manifest.items() if k not in ("entries", "files", "docs", "provenance")}
    manifest["version"] = args.version
    manifest["sources"] = [*base.manifest["sources"], {
        "report": "aksharantar_tam", "file": receipt["download"]["file"], "url": receipt["source_url"],
        "dataset": DATASET, "revision": REVISION, "sha256": receipt["download"]["sha256"],
        "bytes": receipt["download"]["bytes"], "retrieved_on": retrieved_on,
        "licence": "per pair source: " + ", ".join(f"{s} {lic}" for s, lic in LICENCES.items()),
        "members": {f["file"]: f["sha256"] for f in receipt["files"]}}]
    manifest["transforms"] = [*base.manifest["transforms"], *TRANSFORMS]
    manifest["aliases"] = {RULE: {k: v for k, v in report.items() if k != "collisions"},
                           "collisions": {k: report["collisions"][k] for k in ("before", "after")},
                           "collision_keys_new": report["collisions"]["new_keys"],
                           "collision_keys_cross_name": report["collisions"]["cross_name_keys"]}
    manifest["base"] = {"pack": base.ref, "builder": base.manifest.get("builder")}
    manifest["builder"] = {"script": "scripts/vocab/add_aksharantar_aliases.py", "commit": commit, "dirty": dirty}
    provenance = {**base.manifest["provenance"], **prov}
    docs = {"CHANGES.md": changes_markdown(base.name, args.version, entries, base) + aliases_section(report)}
    out = write_pack(args.out_root / args.version, entries, manifest, dict(base.extras), compress=True,
                     provenance=provenance, docs=docs)
    print(json.dumps({"out": str(out), **{k: v for k, v in report.items() if k != "collisions"},
                      "collisions": {k: (v if isinstance(v, int) else len(v)) for k, v in report["collisions"].items()}},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
