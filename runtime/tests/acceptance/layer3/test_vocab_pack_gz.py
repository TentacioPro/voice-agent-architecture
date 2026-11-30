"""The slim, compressed pack format (D048): provenance by reference, gzip with a decompression limit."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pytest

from voice_runtime.workflow.civic.vocab.pack import PackError, entry_errors, load_pack, write_pack

pytestmark = pytest.mark.layer3

PROVENANCE = {
    "lgd@2026-11-30": {"source": "lgd", "reports": ["villages"], "retrieved_on": "2026-11-30",
                       "licence": "LGD-copyright-policy"},
}
MANIFEST = {"name": "lgd_tn", "version": "gz-test", "status": "candidate"}


def entry(code: str = "1", **over) -> dict:
    e = {"id": f"lgd:village:{code}", "kind": "village", "lgd_code": code,
         "names": {"official": [{"text": f"Village {code}", "lang": "en", "source": "lgd"}]},
         "provenance": ["lgd@2026-11-30"]}
    e.update(over)
    return e


def write(tmp_path: Path, entries: list[dict]) -> Path:
    return write_pack(tmp_path / "p", entries, MANIFEST, compress=True, provenance=PROVENANCE)


def test_provenance_by_reference_and_no_empty_fields_is_valid():
    assert entry_errors(entry(), PROVENANCE) == []


def test_an_unknown_provenance_reference_is_refused():
    assert any("unknown provenance" in e for e in entry_errors(entry(provenance=["nope@1"]), PROVENANCE))


def test_a_share_alike_provenance_record_is_refused():
    prov = {"dk@1": {"source": "dakshina", "retrieved_on": "2026-11-30", "licence": "CC-BY-SA-4.0"}}
    e = entry(provenance=["dk@1"], names={"official": [{"text": "X", "lang": "en", "source": "dakshina"}]})
    assert any("share-alike" in err for err in entry_errors(e, prov))


def test_the_compressed_pack_records_both_hashes_and_the_size(tmp_path: Path):
    out = write(tmp_path, [entry("2"), entry("1")])
    m = json.loads((out / "MANIFEST.json").read_text("utf-8"))["entries"]
    blob = (out / m["file"]).read_bytes()
    raw = gzip.decompress(blob)
    assert m["file"] == "entries.jsonl.gz"
    assert m["sha256"] == hashlib.sha256(blob).hexdigest()
    assert m["sha256_uncompressed"] == hashlib.sha256(raw).hexdigest()
    assert m["bytes_uncompressed"] == len(raw)
    assert [e["lgd_code"] for e in load_pack(out).entries] == ["1", "2"]
    assert "pronunciation" not in raw.decode() and '"recognition"' not in raw.decode()


def test_the_compressed_pack_is_reproducible(tmp_path: Path):
    a = write_pack(tmp_path / "a", [entry()], MANIFEST, compress=True, provenance=PROVENANCE)
    b = write_pack(tmp_path / "b", [entry()], MANIFEST, compress=True, provenance=PROVENANCE)
    assert (a / "entries.jsonl.gz").read_bytes() == (b / "entries.jsonl.gz").read_bytes()


def test_decompression_stops_at_the_recorded_size(tmp_path: Path):
    """A gzip that inflates past the manifest's bytes_uncompressed is refused before it is all in memory."""
    out = write(tmp_path, [entry()])
    m = json.loads((out / "MANIFEST.json").read_text("utf-8"))
    bomb = gzip.compress(b"\n" * 50_000_000, mtime=0)  # 50 MB of newlines from about 50 KB
    (out / "entries.jsonl.gz").write_bytes(bomb)
    m["entries"]["sha256"] = hashlib.sha256(bomb).hexdigest()  # an attacker who can edit the file can edit this
    (out / "MANIFEST.json").write_text(json.dumps(m), "utf-8")
    with pytest.raises(PackError, match="decompress"):
        load_pack(out)


def test_an_uncompressed_hash_mismatch_is_refused(tmp_path: Path):
    out = write(tmp_path, [entry()])
    m = json.loads((out / "MANIFEST.json").read_text("utf-8"))
    other = gzip.compress(json.dumps(entry("9")).encode() + b"\n", mtime=0)
    (out / "entries.jsonl.gz").write_bytes(other)
    m["entries"]["sha256"] = hashlib.sha256(other).hexdigest()
    m["entries"]["bytes_uncompressed"] = len(gzip.decompress(other))
    (out / "MANIFEST.json").write_text(json.dumps(m), "utf-8")
    with pytest.raises(PackError, match="uncompressed"):
        load_pack(out)
