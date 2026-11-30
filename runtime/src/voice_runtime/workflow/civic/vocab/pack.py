"""Vocabulary pack files: write, verify, and load (D048).

Layout of one pack version:

    <pack>/<version>/entries.jsonl   one JSON object per line, sorted by id, UTF-8, LF
    <pack>/<version>/MANIFEST.json   sources, licences, transforms, counts, and sha256 of entries.jsonl
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Share-alike data never enters a merged pack (D048): it lives in a separate pack or is eval only.
SHARE_ALIKE = frozenset({"CC-BY-SA-4.0", "ODbL-1.0"})
ENTRY_KEYS = ("id", "kind", "lgd_code", "names", "pronunciation", "provenance")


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


def entry_errors(entry: Mapping[str, Any]) -> list[str]:
    """Why an entry may not enter a pack; empty when it may."""
    errs = [f"missing {k}" for k in ENTRY_KEYS if k not in entry]
    prov = entry.get("provenance") or []
    if not prov:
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
) -> Path:
    """Write entries.jsonl, any extra JSON files (for example joins.json), and MANIFEST.json.

    Refuses any entry with `entry_errors`. The manifest records the sha256 of every file it lists.
    """
    rows = sorted(entries, key=lambda e: e["id"])
    bad = {e.get("id", "?"): errs for e in rows if (errs := entry_errors(e))}
    if bad:
        raise PackError(f"{len(bad)} entries refused, e.g. {next(iter(bad.items()))}")
    ids = [e["id"] for e in rows]
    if len(set(ids)) != len(ids):
        raise PackError("duplicate entry ids")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise PackError(f"{out_dir} is not empty: a pack version is written once")
    out_dir.mkdir(parents=True, exist_ok=True)
    data = "".join(_line(e) + "\n" for e in rows).encode("utf-8")
    (out_dir / "entries.jsonl").write_bytes(data)
    m = dict(manifest)
    m["entries"] = {"file": "entries.jsonl", "count": len(rows), "sha256": hashlib.sha256(data).hexdigest()}
    m["files"] = {}
    for name, obj in sorted((extras or {}).items()):
        blob = (json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
        (out_dir / name).write_bytes(blob)
        m["files"][name] = hashlib.sha256(blob).hexdigest()
    (out_dir / "MANIFEST.json").write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    return out_dir


def load_pack(pack_dir: Path) -> Pack:
    """Load and verify a pack: manifest hash, entry count, and every entry's provenance."""
    manifest = json.loads((pack_dir / "MANIFEST.json").read_text("utf-8"))
    meta = manifest.get("entries") or {}
    data = (pack_dir / meta.get("file", "entries.jsonl")).read_bytes()
    if hashlib.sha256(data).hexdigest() != meta.get("sha256"):
        raise PackError(f"{pack_dir}: entries sha256 does not match the manifest")
    entries = tuple(json.loads(line) for line in data.decode("utf-8").splitlines() if line)
    if len(entries) != meta.get("count"):
        raise PackError(f"{pack_dir}: {len(entries)} entries, manifest says {meta.get('count')}")
    for e in entries:
        if errs := entry_errors(e):
            raise PackError(f"{pack_dir}: entry {e.get('id', '?')}: {'; '.join(errs)}")
    extras = {}
    for name, digest in (manifest.get("files") or {}).items():
        if Path(name).name != name or name in ("entries.jsonl", "MANIFEST.json"):
            raise PackError(f"{pack_dir}: manifest file name {name!r} must be a plain file in the pack")
        blob = (pack_dir / name).read_bytes()
        if hashlib.sha256(blob).hexdigest() != digest:
            raise PackError(f"{pack_dir}: {name} sha256 does not match the manifest")
        extras[name] = json.loads(blob)
    return Pack(manifest["name"], manifest["version"], manifest, entries, extras)
