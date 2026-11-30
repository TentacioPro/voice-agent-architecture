"""Write RECEIPT.json beside one downloaded source in the vocabulary cache (D048). Standard library only.

    python -I scripts/vocab/write_receipt.py <download> --raw <extracted dir> --source-url URL \
        --retrieved-at 2026-11-30T13:55:22+05:30 --licence-file <policy.txt> --note "..."

Records the bytes and sha256 of the download and of every file under `--raw`, plus the licence text
as fetched. Refuses to overwrite an existing receipt.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path


def digest(p: Path) -> dict:
    h, n = hashlib.sha256(), 0
    with p.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
            n += len(chunk)
    return {"bytes": n, "sha256": h.hexdigest()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("download", type=Path)
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--source-url", required=True)
    ap.add_argument("--retrieved-at", required=True)
    ap.add_argument("--retrieved-by", default="manual download by the project owner (captcha form)")
    ap.add_argument("--licence-id", required=True)
    ap.add_argument("--licence-url", required=True)
    ap.add_argument("--licence-file", type=Path, required=True)
    ap.add_argument("--members", type=Path, help="JSON from safe_unzip.py --extract (member -> file names)")
    ap.add_argument("--note", action="append", default=[])
    args = ap.parse_args()
    out = args.download.parent / "RECEIPT.json"
    if out.exists():
        raise SystemExit(f"refused: {out} exists")
    names = {}
    if args.members:
        names = {m["file"]: m["member"] for m in json.loads(args.members.read_text("utf-8"))}
    files = []
    for p in sorted(x for x in args.raw.rglob("*") if x.is_file()):
        rel = p.relative_to(args.raw).as_posix()
        files.append({"file": f"{args.raw.name}/{rel}", "zip_member": names.get(rel), **digest(p)})
    receipt = {
        "source_url": args.source_url,
        "retrieved_at": args.retrieved_at,
        "retrieved_by": args.retrieved_by,
        "received_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "download": {"file": args.download.name, **digest(args.download)},
        "files": files,
        "licence": {"id": args.licence_id, "url": args.licence_url,
                    "text": args.licence_file.read_text("utf-8").strip()},
        "notes": args.note,
    }
    out.write_text(json.dumps(receipt, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
