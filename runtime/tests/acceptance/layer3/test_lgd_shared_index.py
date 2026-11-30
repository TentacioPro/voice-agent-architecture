"""One LGD index per worker process (D048): every call shares it, and the pack is loaded once."""

from __future__ import annotations

import pytest

from voice_runtime.workflow.civic.research import ASSETS, CivicPlugin
from voice_runtime.workflow.civic.session import GrievanceSession
from voice_runtime.workflow.civic.vocab import lgd

pytestmark = pytest.mark.layer3

PACK = ASSETS / "data" / "vocab" / "lgd_tn" / "2026-11-30"


def test_two_sessions_share_one_index_and_one_load(store, monkeypatch):
    loads = []
    real = lgd.load_pack
    monkeypatch.setattr(lgd, "load_pack", lambda path: loads.append(path) or real(path))
    lgd.clear_shared_indexes()
    a = GrievanceSession("share-a", store=store, plugin=CivicPlugin(lgd=lgd.shared_index(PACK)))
    b = GrievanceSession("share-b", store=store, plugin=CivicPlugin(lgd=lgd.shared_index(PACK)))
    assert a.plugin.lgd is b.plugin.lgd
    assert len(loads) == 1
