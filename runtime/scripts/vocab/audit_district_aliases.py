"""Audit every alias in the district file with the LGD alias guard (D048). Read-only; prints JSON.

    uv run python -I scripts/vocab/audit_district_aliases.py [--pack <pack dir>]

For each district's own name and alias (ward numbers aside), the audit takes the body the research
mapping gives, after reviewed alias corrections, and the LGD local bodies of any tier the alias names.
A hit is an alias that names LGD bodies of which none is the mapped body: the guard sends such a route
to review. `masked` notes an alias the caller's words resolve elsewhere first (a local body's own name).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from voice_runtime.workflow.civic.research import ASSETS, CivicPlugin, load_research, tokens
from voice_runtime.workflow.civic.vocab.lgd import shared_index

PACKS = ASSETS / "data" / "vocab" / "lgd_tn"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack", type=Path, help="the pack version (default: the newest)")
    args = ap.parse_args()
    pack = args.pack or max((d for d in PACKS.iterdir() if d.is_dir()), key=lambda d: d.name)
    index = shared_index(pack)
    plugin = CivicPlugin(lgd=index)
    router = load_research().router
    moved = {(c["district"], c["alias"]) for c in router.alias_corrections}
    districts = json.loads((ASSETS / "data/geo/tn_38_districts.json").read_text("utf-8"))["districts"]
    hits, checked = [], 0
    for d in districts:
        primary = router._primary_local_body(d["name"])
        for alias in [d["name"], *(a for a in d.get("aliases", []) if not a.lower().startswith("ward "))]:
            checked += 1
            if (d["name"], alias) in moved or primary.local_body is None:
                continue
            joined = index.joined_body(primary.local_body)
            named = index.bodies_named(alias)
            if joined is None or not named or joined.lgd_code in named:
                continue
            first = plugin.read(alias).place
            hits.append({
                "district": d["name"], "alias": alias, "research_body": primary.local_body,
                "research_lgd": joined.lgd_code,
                "names_lgd": [{"lgd_code": b.lgd_code, "kind": b.kind, "name": b.name, "district": b.district}
                              for b in named.values()],
                **({"masked": f"resolves first to {first.local_body}"}
                   if first is not None and first.local_body != primary.local_body else {}),
                "words": len(tokens(alias)),
            })
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"pack": index.ref, "aliases_checked": checked, "corrected": sorted(a for _, a in moved),
                      "hits": hits}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
