"""Snapshots and stored drafts carry the data versions read from the data itself (D045).

Checks read each version from its data file, never as a literal, so a vocabulary or locale update
(D045, D046) needs no check edit. Bugs caught: a snapshot or draft that reports a stale or cached
locale version; a locale file whose version field is missing or empty.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from voice_runtime.workflow.civic import session as session_module

from .conftest import say

pytestmark = pytest.mark.layer3

ASSETS = Path(session_module.__file__).resolve().parent / "assets"


def active_locale_file() -> dict:
    providers = yaml.safe_load((ASSETS / "config/providers.yaml").read_text(encoding="utf-8"))
    return yaml.safe_load((ASSETS / providers["active_locale"]).read_text(encoding="utf-8"))


def test_snapshot_and_draft_carry_the_locale_files_version(new_session, store):
    version = str(active_locale_file().get("version", ""))
    assert version, "the active locale file has no version"
    s = new_session("locale-version")
    snap = say(s, "Coimbatore Gandhipuram 3rd street-la streetlight eriyala")
    assert snap.versions["locale"] == version
    assert store.get("locale-version").payload["versions"]["locale"] == version
