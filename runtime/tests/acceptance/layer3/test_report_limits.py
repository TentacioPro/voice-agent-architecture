"""Per-report reader limits (D048): only the ULB ward-coverage report, recognised by its headers, may be larger.

The limits are shrunk for the test so small synthetic workbooks cross them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from voice_runtime.workflow.civic.vocab import lgd_build
from voice_runtime.workflow.civic.vocab import spreadsheetml as sx
from voice_runtime.workflow.civic.vocab.lgd_build import read_report
from voice_runtime.workflow.civic.vocab.spreadsheetml import Limits, SpreadsheetError, read_rows

pytestmark = pytest.mark.layer3

HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" '
    'xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Worksheet ss:Name="Report"><Table>'
)
TAIL = "</Table></Worksheet></Workbook>"
ULB_COVERAGE = ["S.No.", "Local Body Code", "Local Body Name", "Ward Code", "Ward Number", "Ward Name",
                "District Code", "District Name", "Subdistrict Code", "Subdistrict Name"]
DISTRICTS = ["S. No.", "District Code", "District Version", "District Name", "Census 2001 Code", "Census 2011 Code"]


def row(cells: list[str]) -> str:
    return "<Row>" + "".join(f'<Cell><Data ss:Type="String">{c}</Data></Cell>' for c in cells) + "</Row>"


def workbook(header: list[str], rows: int) -> str:
    body = [row(["Local Government Directory"]), row(["Report of Tamil Nadu(State Code:33) State"]), row(header)]
    body += [row([str(i), *[str(1000 + i)] * (len(header) - 1)]) for i in range(rows)]
    return HEAD + "".join(body) + TAIL


@pytest.fixture
def small_limits(monkeypatch):
    monkeypatch.setattr(sx, "MAX_FILE_BYTES", 4_000)
    monkeypatch.setattr(sx, "MAX_ROWS", 40)
    monkeypatch.setitem(lgd_build.REPORT_LIMITS, "ulb_ward_coverage", Limits(max_bytes=40_000, max_rows=400))


def write(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.write_bytes(text.encode("utf-8"))
    return p


def test_the_ulb_ward_coverage_report_gets_its_override(tmp_path, small_limits):
    p = write(tmp_path, "a.xls", workbook(ULB_COVERAGE, 60))
    assert 4_000 < p.stat().st_size < 40_000
    r = read_report(p)
    assert r is not None and r.name == "ulb_ward_coverage" and len(r.rows) == 60
    assert r.limits_override == {"max_bytes": 40_000, "max_rows": 400}


def test_no_other_report_gets_the_override(tmp_path, small_limits):
    p = write(tmp_path, "d.xls", workbook(DISTRICTS, 60))
    assert 4_000 < p.stat().st_size < 40_000
    with pytest.raises((SpreadsheetError, ValueError), match="limit"):
        read_report(p)


def test_a_ulb_coverage_file_name_does_not_earn_the_override(tmp_path, small_limits):
    p = write(tmp_path, "uLBWardforStateWithCov2026-11-30.xls", workbook(DISTRICTS, 60))
    with pytest.raises((SpreadsheetError, ValueError), match="limit"):
        read_report(p)


def test_the_override_has_its_own_ceiling(tmp_path, small_limits):
    p = write(tmp_path, "big.xls", workbook(ULB_COVERAGE, 600))
    assert p.stat().st_size > 40_000
    with pytest.raises((SpreadsheetError, ValueError), match="limit"):
        read_report(p)


def test_default_reports_keep_the_default_limits(tmp_path, small_limits):
    p = write(tmp_path, "ok.xls", workbook(DISTRICTS, 3))
    r = read_report(p)
    assert r is not None and r.name == "districts" and r.limits_override is None


def test_a_doctype_across_a_chunk_edge_is_found(tmp_path, monkeypatch):
    monkeypatch.setattr(sx, "SCAN_CHUNK", 64)
    pad = " " * (64 - len('<?xml version="1.0" encoding="UTF-8"?>\n') - 4)
    text = '<?xml version="1.0" encoding="UTF-8"?>\n' + pad + "<!DOCTYPE Workbook>" + HEAD.split("\n", 1)[1] + TAIL
    assert text.encode().index(b"<!DOCTYPE") < 64 < text.encode().index(b"<!DOCTYPE") + 9
    with pytest.raises(SpreadsheetError, match="DOCTYPE"):
        read_rows(write(tmp_path, "edge.xls", text))
