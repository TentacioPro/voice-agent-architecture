"""The SpreadsheetML 2003 reader for LGD downloads (D048): read-only, size-limited, and DTD-free."""

from __future__ import annotations

from pathlib import Path

import pytest

from voice_runtime.workflow.civic.vocab import spreadsheetml as sx
from voice_runtime.workflow.civic.vocab.spreadsheetml import SpreadsheetError, read_rows, read_table

pytestmark = pytest.mark.layer3

HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<?mso-application progid="Excel.Sheet"?>\n'
    '<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" '
    'xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Worksheet ss:Name="Report"><Table>'
)
TAIL = "</Table></Worksheet></Workbook>"


def cell(text: str, index: int | None = None, kind: str = "String") -> str:
    idx = f' ss:Index="{index}"' if index else ""
    return f'<Cell{idx}><Data ss:Type="{kind}">{text}</Data></Cell>'


def row(*cells: str) -> str:
    return "<Row>" + "".join(cells) + "</Row>"


LGD_LIKE = HEAD + "".join([
    row(cell("Local Government Directory", 1)),
    row(cell("All Districts of Tamil Nadu(State Code:33) State", 1)),
    row(cell("", 1)),
    row(cell("S. No.", 1), cell("District Code", 2), cell("District Name", 3), cell("District Name", 4)),
    row(cell("(In English)", 3), cell("(In Local)", 4)),
    row(cell("1", 1, "Number"), cell("603", 2, "Number"), cell("Chennai", 3), cell("சென்னை", 4)),
    row(cell("2", 1, "Number"), cell("604", 2, "Number"), cell("Coimbatore", 3)),
    row(cell("Nov 30, 2026, 1:55 PM", 1)),
]) + TAIL


def write(tmp_path: Path, text: str, name: str = "r.xls") -> Path:
    p = tmp_path / name
    p.write_bytes(text.encode("utf-8"))
    return p


def test_reads_an_lgd_style_table(tmp_path: Path):
    t = read_table(write(tmp_path, LGD_LIKE))
    assert t.sheet == "Report"
    assert t.title[1] == "All Districts of Tamil Nadu(State Code:33) State"
    assert t.header == ("S. No.", "District Code", "District Name (In English)", "District Name (In Local)")
    assert t.rows == (("1", "603", "Chennai", "சென்னை"), ("2", "604", "Coimbatore", ""))
    assert t.footer == ("Nov 30, 2026, 1:55 PM",)


def test_index_gaps_become_empty_cells(tmp_path: Path):
    text = HEAD + row(cell("a", 1), cell("c", 3)) + TAIL
    assert read_rows(write(tmp_path, text)) == [("Report", [["a", "", "c"]])]


@pytest.mark.parametrize("prolog", [
    '<!DOCTYPE Workbook [<!ENTITY x "boom">]>',
    '<!DOCTYPE Workbook SYSTEM "http://example.invalid/x.dtd">',
    '<!doctype Workbook>',
])
def test_any_doctype_is_refused(tmp_path: Path, prolog: str):
    text = LGD_LIKE.replace('<?mso-application progid="Excel.Sheet"?>\n', prolog + "\n", 1)
    with pytest.raises(SpreadsheetError, match="(?i)doctype|dtd"):
        read_rows(write(tmp_path, text))


def test_a_cell_over_the_limit_refuses_the_file(tmp_path: Path):
    text = HEAD + row(cell("x" * (sx.MAX_CELL_CHARS + 1), 1)) + TAIL
    with pytest.raises(SpreadsheetError, match="cell"):
        read_rows(write(tmp_path, text))


def test_too_many_cells_in_a_row_refuses_the_file(tmp_path: Path):
    text = HEAD + row(cell("x", sx.MAX_CELLS + 1)) + TAIL
    with pytest.raises(SpreadsheetError, match="cells"):
        read_rows(write(tmp_path, text))


def test_too_many_rows_refuses_the_file(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sx, "MAX_ROWS", 3)
    with pytest.raises(SpreadsheetError, match="rows"):
        read_rows(write(tmp_path, LGD_LIKE))


def test_a_file_over_the_byte_limit_is_refused_before_parsing(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sx, "MAX_FILE_BYTES", 100)
    with pytest.raises(SpreadsheetError, match="bytes"):
        read_rows(write(tmp_path, LGD_LIKE))


def test_cells_out_of_order_refuse_the_file(tmp_path: Path):
    text = HEAD + row(cell("b", 2), cell("a", 1)) + TAIL
    with pytest.raises(SpreadsheetError, match="order"):
        read_rows(write(tmp_path, text))


def test_reading_never_changes_the_file(tmp_path: Path):
    p = write(tmp_path, LGD_LIKE)
    before = p.read_bytes(), p.stat().st_mtime_ns
    read_table(p)
    assert (p.read_bytes(), p.stat().st_mtime_ns) == before


def test_a_non_numeric_cell_index_refuses_the_file(tmp_path: Path):
    text = HEAD + '<Row><Cell ss:Index="x"><Data ss:Type="String">a</Data></Cell></Row>' + TAIL
    with pytest.raises(SpreadsheetError, match="index"):
        read_rows(write(tmp_path, text))


def sheet(name: str, rows: list[str]) -> str:
    return f'<Worksheet ss:Name="{name}"><Table>' + "".join(rows) + "</Table></Worksheet>"


TWO_SHEETS_HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" '
    'xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">'
)


def test_a_continuation_sheet_is_joined_when_the_serial_carries_on(tmp_path: Path):
    first = sheet("Report", [row(cell("Title", 1)), row(cell("S.No.", 1), cell("Code", 2)),
                             row(cell("1", 1), cell("a", 2)), row(cell("2", 1), cell("b", 2))])
    second = sheet("Report1", [row(cell("3", 1), cell("c", 2)), row(cell("Nov 30, 2026", 1))])
    t = read_table(write(tmp_path, TWO_SHEETS_HEAD + first + second + "</Workbook>"))
    assert t.rows == (("1", "a"), ("2", "b"), ("3", "c"))
    assert t.footer == ("Nov 30, 2026",)


def test_a_second_sheet_that_does_not_continue_the_serial_is_refused(tmp_path: Path):
    first = sheet("Report", [row(cell("S.No.", 1), cell("Code", 2)), row(cell("1", 1), cell("a", 2))])
    second = sheet("Other", [row(cell("S.No.", 1), cell("Code", 2)), row(cell("1", 1), cell("z", 2))])
    with pytest.raises(SpreadsheetError, match="sheet"):
        read_table(write(tmp_path, TWO_SHEETS_HEAD + first + second + "</Workbook>"))
