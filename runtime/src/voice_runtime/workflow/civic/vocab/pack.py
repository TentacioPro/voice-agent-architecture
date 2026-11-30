"""Vocabulary pack files: write, verify, and load (D048).

Layout of one pack version:

    <pack>/<version>/entries.jsonl(.gz)  one JSON object per line, sorted by id, UTF-8, LF
    <pack>/<version>/MANIFEST.json       sources, licences, provenance records, transforms, counts, hashes

A compressed pack records the sha256 of the .gz bytes and of the uncompressed text, and the uncompressed
size; the loader stops decompressing past that size. Entries may cite provenance by ID from the
manifest's `provenance` map instead of repeating it.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Share-alike data never enters a merged pack (D048): it lives in a separate pack or is eval only.
SHARE_ALIKE = frozenset({"CC-BY-SA-4.0", "ODbL-1.0"})
ENTRY_KEYS = ("id", "kind", "lgd_code", "names", "provenance")
CHUNK = 1 << 20


class PackError(ValueError):
    """A pack that fails verification. Nothing from it is used."""


@dataclass(frozen=True)
class Pack:
    name: str
    version: str
    manifest: Mapping[str, Any]
    entries: tuple[Mapping[str, Any], ...]
    extras: Mapping[str, Any] = field(default_factory=dict)

    @property
    def ref(self) -> str:
        return f"{self.name}@{self.version}"


PROVENANCE_KEYS = ("source", "licence", "retrieved_on")


def entry_errors(entry: Mapping[str, Any], provenance: Mapping[str, Mapping[str, Any]] | None = None) -> list[str]:
    """Why an entry may not enter a pack; empty when it may.

    Provenance is inline records, or IDs into `provenance` (the manifest's map).
    """
    errs = [f"missing {k}" for k in ENTRY_KEYS if k not in entry]
    prov = []
    for ref in entry.get("provenance") or []:
        if isinstance(ref, str):
            if provenance is None or ref not in provenance:
                errs.append(f"unknown provenance {ref!r}")
                continue
            prov.append(provenance[ref])
        else:
            prov.append(ref)
    if not prov and not errs:
        errs.append("no provenance: every entry needs a source and licence")
    for i, p in enumerate(prov):
        errs += [f"provenance[{i}] missing {k}" for k in PROVENANCE_KEYS if not p.get(k)]
        if p.get("licence") in SHARE_ALIKE:
            errs.append(f"provenance[{i}] licence {p['licence']} is share-alike; keep it out of merged packs")
    sources = {p.get("source") for p in prov}
    names = entry.get("names") or {}
    if set(names) - {"official", "recognition"}:
        errs.append(f"unknown name groups {sorted(set(names) - {'official', 'recognition'})}")
    official = names.get("official") or []
    if not official:
        errs.append("no official name")
    for n in official:
        if not (isinstance(n, Mapping) and n.get("text") and n.get("lang") in ("en", "ta")):
            errs.append(f"official name {n!r} needs text and lang en or ta")
        elif n.get("source") not in sources:
            errs.append(f"official name {n['text']!r} cites {n.get('source')!r}, not one of the entry's sources")
    texts = {n.get("text") for n in official if isinstance(n, Mapping)}
    for r in names.get("recognition") or []:
        if not (isinstance(r, Mapping) and r.get("form") and r.get("derived_from") and (r.get("rule") or r.get("source"))):
            errs.append(f"recognition alias {r!r} must name its form, derived_from, and a rule or source")
        elif r["derived_from"] not in texts:
            errs.append(f"recognition alias {r['form']!r} is derived from {r['derived_from']!r}, not an official name")
        elif r.get("source") and r["source"] not in sources:
            errs.append(f"recognition alias {r['form']!r} cites {r['source']!r}, not one of the entry's sources")
        elif bad := sorted({p.get("source") for p in r.get("pairs") or [] if p.get("source") not in sources}):
            errs.append(f"recognition alias {r['form']!r} cites pairs from {bad}, not the entry's sources")
    return errs


def official_names(entry: Mapping[str, Any], lang: str | None = None) -> list[str]:
    """The names that may be spoken or written into a petition. Recognition aliases never are (D048)."""
    return [n["text"] for n in entry["names"]["official"] if lang is None or n["lang"] == lang]


def _line(entry: Mapping[str, Any]) -> str:
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_pack(
    out_dir: Path,
    entries: Iterable[Mapping[str, Any]],
    manifest: Mapping[str, Any],
    extras: Mapping[str, Any] | None = None,
    *,
    compress: bool = False,
    provenance: Mapping[str, Mapping[str, Any]] | None = None,
    docs: Mapping[str, str] | None = None,
) -> Path:
    """Write entries.jsonl (or .jsonl.gz), any extra JSON files (for example joins.json), and MANIFEST.json.

    Refuses any entry with `entry_errors`. The manifest records the sha256 of every file it lists, and
    `provenance` becomes the manifest's map that entries cite by ID.
    """
    rows = sorted(entries, key=lambda e: e["id"])
    bad = {e.get("id", "?"): errs for e in rows if (errs := entry_errors(e, provenance))}
    if bad:
        raise PackError(f"{len(bad)} entries refused, e.g. {next(iter(bad.items()))}")
    ids = [e["id"] for e in rows]
    if len(set(ids)) != len(ids):
        raise PackError("duplicate entry ids")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise PackError(f"{out_dir} is not empty: a pack version is written once")
    out_dir.mkdir(parents=True, exist_ok=True)
    data = "".join(_line(e) + "\n" for e in rows).encode("utf-8")
    m = dict(manifest)
    if provenance is not None:
        m["provenance"] = {k: dict(v) for k, v in sorted(provenance.items())}
    if compress:
        blob = _gzip(data)
        (out_dir / "entries.jsonl.gz").write_bytes(blob)
        m["entries"] = {"file": "entries.jsonl.gz", "count": len(rows), "sha256": hashlib.sha256(blob).hexdigest(),
                        "sha256_uncompressed": hashlib.sha256(data).hexdigest(), "bytes_uncompressed": len(data)}
    else:
        (out_dir / "entries.jsonl").write_bytes(data)
        m["entries"] = {"file": "entries.jsonl", "count": len(rows), "sha256": hashlib.sha256(data).hexdigest()}
    m["files"] = {}
    for name, obj in sorted((extras or {}).items()):
        blob = (json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
        (out_dir / name).write_bytes(blob)
        m["files"][name] = hashlib.sha256(blob).hexdigest()
    if docs:
        m["docs"] = {}
        for name, text in sorted(docs.items()):
            if Path(name).name != name or not name.endswith(".md"):
                raise PackError(f"doc name {name!r} must be a plain .md file")
            blob = text.encode("utf-8")
            (out_dir / name).write_bytes(blob)
            m["docs"][name] = hashlib.sha256(blob).hexdigest()
    (out_dir / "MANIFEST.json").write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    return out_dir


def load_pack(pack_dir: Path) -> Pack:
    """Load and verify a pack: manifest hash, entry count, and every entry's provenance."""
    manifest = json.loads((pack_dir / "MANIFEST.json").read_text("utf-8"))
    meta = manifest.get("entries") or {}
    fname = meta.get("file", "entries.jsonl")
    if fname not in ("entries.jsonl", "entries.jsonl.gz"):
        raise PackError(f"{pack_dir}: entries file {fname!r} is not entries.jsonl or entries.jsonl.gz")
    data = (pack_dir / fname).read_bytes()
    if hashlib.sha256(data).hexdigest() != meta.get("sha256"):
        raise PackError(f"{pack_dir}: entries sha256 does not match the manifest")
    if fname.endswith(".gz"):
        data = _gunzip(data, meta.get("bytes_uncompressed"), pack_dir)
        if hashlib.sha256(data).hexdigest() != meta.get("sha256_uncompressed"):
            raise PackError(f"{pack_dir}: uncompressed entries sha256 does not match the manifest")
    entries = tuple(json.loads(line) for line in data.decode("utf-8").splitlines() if line)
    if len(entries) != meta.get("count"):
        raise PackError(f"{pack_dir}: {len(entries)} entries, manifest says {meta.get('count')}")
    prov_map = manifest.get("provenance")
    for e in entries:
        if errs := entry_errors(e, prov_map):
            raise PackError(f"{pack_dir}: entry {e.get('id', '?')}: {'; '.join(errs)}")
    extras = {}
    for name, digest in (manifest.get("files") or {}).items():
        if Path(name).name != name or name in ("entries.jsonl", "MANIFEST.json"):
            raise PackError(f"{pack_dir}: manifest file name {name!r} must be a plain file in the pack")
        blob = (pack_dir / name).read_bytes()
        if hashlib.sha256(blob).hexdigest() != digest:
            raise PackError(f"{pack_dir}: {name} sha256 does not match the manifest")
        extras[name] = json.loads(blob)
    for name, digest in (manifest.get("docs") or {}).items():
        if Path(name).name != name or not name.endswith(".md"):
            raise PackError(f"{pack_dir}: doc name {name!r} must be a plain .md file in the pack")
        if hashlib.sha256((pack_dir / name).read_bytes()).hexdigest() != digest:
            raise PackError(f"{pack_dir}: {name} sha256 does not match the manifest")
    return Pack(manifest["name"], manifest["version"], manifest, entries, extras)


def _gzip(data: bytes) -> bytes:
    """Reproducible gzip: no file name and a zero timestamp, so the same entries give the same bytes."""
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as gz:
        gz.write(data)
    return buf.getvalue()


def _gunzip(blob: bytes, limit: Any, pack_dir: Path) -> bytes:
    """Decompress in chunks and stop as soon as the output would pass the manifest's recorded size."""
    if not isinstance(limit, int) or limit < 0:
        raise PackError(f"{pack_dir}: a compressed pack must record bytes_uncompressed")
    out = bytearray()
    with gzip.GzipFile(fileobj=io.BytesIO(blob), mode="rb") as gz:
        while chunk := gz.read(min(CHUNK, limit + 1 - len(out))):
            out += chunk
            if len(out) > limit:
                raise PackError(f"{pack_dir}: decompressing past the recorded {limit} bytes; refused")
    return bytes(out)


def provenance_by_reference(entries: Iterable[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Move inline provenance records into one map, cited from each entry by ID."""
    refs: dict[str, dict[str, Any]] = {}
    out = []
    for e in entries:
        ids = []
        for rec in e["provenance"]:
            if isinstance(rec, str):
                ids.append(rec)
                continue
            what = "+".join(rec.get("reports", [])) or rec.get("report") or rec.get("file", "")
            key = f"{rec['source']}:{what}@{rec['retrieved_on']}"
            if refs.setdefault(key, dict(rec)) != dict(rec):
                raise PackError(f"two different provenance records would share the ID {key!r}")
            ids.append(key)
        out.append({**e, "provenance": ids})
    return out, refs


def changes_markdown(name: str, version: str, entries: list[Mapping[str, Any]], previous: Pack | None,
                     samples: int = 5) -> str:
    """CHANGES.md for a new pack version: counts by kind for a first version, else added, removed, and changed."""
    from collections import Counter

    lines = [f"# {name} {version}", ""]
    if previous is None:
        kinds = Counter(e["kind"] for e in entries)
        lines += ["First version. Entries by kind:", "", "| Kind | Entries |", "|---|---|"]
        lines += [f"| {k} | {n} |" for k, n in sorted(kinds.items())]
        lines += ["", f"Total: {len(entries)}."]
        return "\n".join(lines) + "\n"
    old = {e["id"]: e for e in previous.entries}
    new = {e["id"]: e for e in entries}
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = sorted(i for i in set(new) & set(old) if _line(new[i]) != _line(old[i]))
    lines += [f"Against {previous.ref}: {len(added)} added, {len(removed)} removed, {len(changed)} changed.", ""]
    for title, ids, src in (("Added", added, new), ("Removed", removed, old), ("Changed", changed, new)):
        if ids:
            lines += [f"## {title}", ""]
            lines += [f"- `{i}` {official_names(src[i])[0] if src[i]['names'].get('official') else ''}"
                      for i in ids[:samples]]
            if len(ids) > samples:
                lines.append(f"- and {len(ids) - samples} more")
            lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"
