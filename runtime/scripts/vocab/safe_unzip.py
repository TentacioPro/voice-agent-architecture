"""List, check, and extract one downloaded zip into a new, empty folder (D048). Standard library only.

Run from `runtime/` with an isolated interpreter; the zip and its members are untrusted data:

    python -I scripts/vocab/safe_unzip.py <zip> --list
    python -I scripts/vocab/safe_unzip.py <zip> --extract <new empty dir>

Refuses the whole zip when any member path is absolute, has a drive letter, `..`, a colon, a
backslash, a Windows device name, or a trailing dot or space; resolves outside the target; is a
symlink; repeats another member's name; or when the total uncompressed size is over 500 MB or more
than 100 times the zip's size. `--max-total-mb N` sets the size cap for one run, between 1 and 1024 MB,
and prints the cap to stderr so the receipt can record it. With `--colons-to-dashes`,
a colon in a member's name (the LGD site puts timestamps there) is written as `-`, because on Windows a
colon would open an NTFS alternate data stream instead of a file; the mapping is printed and contents
are unchanged. Members are streamed with a
running byte cap, so a lying header cannot write more than it declared.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import stat
import sys
import zipfile
from pathlib import Path, PurePosixPath

MAX_TOTAL = 500 * 1024 * 1024
CEILING_MB = 1024  # no run may raise the cap past this
# Windows device names: "CON.xls" opens the console, not a file.
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
MAX_RATIO = 100
CHUNK = 1 << 20


def local_name(name: str, colons_to_dashes: bool) -> str:
    return name.replace(":", "-") if colons_to_dashes else name


def problems(zf: zipfile.ZipFile, zip_bytes: int, target: Path | None, colons_to_dashes: bool = False,
             max_total: int = MAX_TOTAL) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    total = 0
    for info in zf.infolist():
        raw = info.filename
        if "\\" in raw or (":" in raw and not colons_to_dashes):
            out.append(f"{raw!r}: backslash or colon in path")
        name = local_name(raw, colons_to_dashes)
        p = PurePosixPath(name)
        mode = info.external_attr >> 16
        if name.startswith(("/", "\\")) or p.is_absolute() or (len(name) > 1 and name[1] == ":"):
            out.append(f"{name!r}: absolute path")
        if ".." in p.parts:
            out.append(f"{name!r}: contains ..")
        if any(part.split(".")[0].casefold() in RESERVED or part != part.rstrip(". ") for part in p.parts):
            out.append(f"{name!r}: a Windows device name or a trailing dot or space")
        if stat.S_ISLNK(mode):
            out.append(f"{name!r}: symlink")
        if name.casefold() in seen:
            out.append(f"{name!r}: duplicate member")
        seen.add(name.casefold())
        if target is not None and not info.is_dir():
            dest = (target / name).resolve()
            if not dest.is_relative_to(target.resolve()):
                out.append(f"{name!r}: resolves outside the target")
        total += info.file_size
    if total > max_total:
        out.append(f"total uncompressed {total} bytes is over {max_total}")
    if total > MAX_RATIO * zip_bytes:
        out.append(f"total uncompressed {total} bytes is over {MAX_RATIO}x the zip's {zip_bytes}")
    return out


def listing(zf: zipfile.ZipFile) -> list[dict]:
    return [
        {"name": i.filename, "compressed": i.compress_size, "uncompressed": i.file_size,
         "is_dir": i.is_dir(), "mode": oct(i.external_attr >> 16),
         "date": "{:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(*i.date_time)}
        for i in zf.infolist()
    ]


def extract(zf: zipfile.ZipFile, target: Path, colons_to_dashes: bool = False) -> list[dict]:
    members = []
    for info in zf.infolist():
        dest = target / local_name(info.filename, colons_to_dashes)
        if info.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        h, n = hashlib.sha256(), 0
        with zf.open(info) as src, dest.open("xb") as dst:
            while chunk := src.read(CHUNK):
                n += len(chunk)
                if n > info.file_size:
                    raise ValueError(f"{info.filename}: more bytes than its declared {info.file_size}")
                h.update(chunk)
                dst.write(chunk)
        members.append({"member": info.filename, "file": dest.relative_to(target).as_posix(), "bytes": n,
                        "sha256": h.hexdigest()})
    return members


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("zip", type=Path)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true")
    g.add_argument("--extract", type=Path, metavar="DIR")
    ap.add_argument("--colons-to-dashes", action="store_true", help="write ':' in member names as '-'")
    ap.add_argument("--max-total-mb", type=int, help=f"size cap for this run, 1 to {CEILING_MB} MB (default 500)")
    args = ap.parse_args()
    c2d = args.colons_to_dashes
    max_total = MAX_TOTAL
    if args.max_total_mb is not None:
        if not 1 <= args.max_total_mb <= CEILING_MB:
            ap.error(f"--max-total-mb must be between 1 and {CEILING_MB}")
        max_total = args.max_total_mb * 1024 * 1024
        print(f"max total {max_total} bytes (--max-total-mb {args.max_total_mb}; default {MAX_TOTAL})", file=sys.stderr)
    zip_bytes = args.zip.stat().st_size
    with zipfile.ZipFile(args.zip) as zf:
        target = args.extract.resolve() if args.extract else None
        issues = problems(zf, zip_bytes, target, c2d, max_total)
        if args.list:
            print(json.dumps({"zip_bytes": zip_bytes, "max_total": max_total, "members": listing(zf),
                              "total_uncompressed": sum(i.file_size for i in zf.infolist()),
                              "problems": issues}, indent=1))
            return 1 if issues else 0
        if issues:
            print("refused:\n  " + "\n  ".join(issues), file=sys.stderr)
            return 1
        if target.exists() and any(target.iterdir()):
            print(f"refused: {target} is not empty", file=sys.stderr)
            return 1
        target.mkdir(parents=True, exist_ok=True)
        print(json.dumps(extract(zf, target, c2d), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
