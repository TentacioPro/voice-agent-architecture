"""The loaded research data carries the import date its MANIFEST records (D039, D045).

Replaces the retired `imported_on == "2026-11-30"` literal: checks read data versions from the data,
so a new import (D048) needs no check edit. Bugs caught: a manifest entry with no import date or a
malformed one; an import dated before its source was checked; the loader serving a manifest other
than the one on disk.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from voice_runtime.workflow.civic.research import DATA_DIR, load_research

pytestmark = pytest.mark.layer3


def test_the_data_carries_the_manifests_imported_on():
    on_disk = {f["file"]: f for f in json.loads((DATA_DIR / "MANIFEST.json").read_text("utf-8"))["files"]}
    loaded = {f["file"]: f for f in load_research().manifest["files"]}
    assert on_disk and set(loaded) == set(on_disk)
    for name, f in on_disk.items():
        imported = date.fromisoformat(f["imported_on"])
        assert imported >= date.fromisoformat(f["checked_on"]), name
        assert loaded[name]["imported_on"] == f["imported_on"], name
