"""Read-only reader for SpreadsheetML 2003 (`<Workbook>` XML that LGD serves as `.xls`). Offline only (D048).

The files are untrusted data. A file is refused, never repaired, when it is over the size limits, has
a DOCTYPE (checked on the raw bytes and again by defusedxml with `forbid_dtd`), declares entities, or
places cells out of order. Uses `defusedxml`, a dev dependency, so only the builder imports this module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, iterparse

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_CELL_CHARS = 256
MAX_CELLS = 64
MAX_ROWS = 100_000
NS = "{urn:schemas-microsoft-com:office:spreadsheet}"
_DOCTYPE = re.compile(rb"<!\s*doctype", re.IGNORECASE)
_SPACE = re.compile(r"\s+")


class SpreadsheetError(ValueError):
    """A workbook that breaks a limit or a safety rule. Nothing from it is used."""


@dataclass(frozen=True)
class Table:
    sheet: str
    title: tuple[str, ...]  # title rows above the header, joined cell text
    header: tuple[str, ...]  # one name per column, a two-row header merged ("Village Name (In Local)")
    rows: tuple[tuple[str, ...], ...]
    footer: tuple[str, ...]  # trailing one-cell rows, such as the generation timestamp


def read_rows(path: Path) -> list[tuple[str, list[list[str]]]]:
    """Every worksheet's rows as cell text, with `ss:Index` gaps filled by empty strings."""
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise SpreadsheetError(f"{path.name}: {size} bytes is over the {MAX_FILE_BYTES} limit")
    if _DOCTYPE.search(path.read_bytes()):
        raise SpreadsheetError(f"{path.name}: a DOCTYPE is not allowed")
    sheets: list[tuple[str, list[list[str]]]] = []
    count = 0
    try:
        for event, el in iterparse(str(path), events=("start", "end"), forbid_dtd=True):
            if event == "start" and el.tag == NS + "Worksheet":
                sheets.append((el.get(NS + "Name") or "", []))
            elif event == "end" and el.tag == NS + "Row":
                if not sheets:
                    raise SpreadsheetError(f"{path.name}: a row outside any worksheet")
                count += 1
                if count > MAX_ROWS:
                    raise SpreadsheetError(f"{path.name}: more than {MAX_ROWS} rows")
                sheets[-1][1].append(_cells(el, path.name))
                el.clear()
    except (ParseError, DefusedXmlException) as exc:
        raise SpreadsheetError(f"{path.name}: {type(exc).__name__}: {exc} (DTDs and entities are refused)") from exc
    return sheets


def _cells(row, name: str) -> list[str]:
    out: list[str] = []
    for c in row.findall(NS + "Cell"):
        idx = c.get(NS + "Index")
        if idx is not None and not idx.isdigit():
            raise SpreadsheetError(f"{name}: cell index {idx!r} is not a number")
        pos = int(idx) if idx else len(out) + 1
        if pos <= len(out):
            raise SpreadsheetError(f"{name}: cells out of order (index {pos} after {len(out)})")
        if pos > MAX_CELLS:
            raise SpreadsheetError(f"{name}: more than {MAX_CELLS} cells in a row")
        out.extend([""] * (pos - 1 - len(out)))
        data = c.find(NS + "Data")
        text = (data.text or "") if data is not None else ""
        if len(text) > MAX_CELL_CHARS:
            raise SpreadsheetError(f"{name}: a cell over {MAX_CELL_CHARS} characters")
        out.append(text)
        across = c.get(NS + "MergeAcross")
        if across and across.isdigit() and int(across) > 0:
            if len(out) + int(across) > MAX_CELLS:
                raise SpreadsheetError(f"{name}: more than {MAX_CELLS} cells in a row")
            out.extend([""] * int(across))
    return out


def _tidy(text: str) -> str:
    return _SPACE.sub(" ", text).strip()


def read_table(path: Path) -> Table:
    """The single worksheet as a table: title rows, merged header, data rows, and footer.

    The header is the first row with two or more non-empty cells. A following row whose non-empty
    cells all start with "(" is a sub-header and is appended to the names above it. Trailing rows
    with at most one non-empty cell are the footer.
    """
    sheets = read_rows(path)
    if len(sheets) != 1:
        raise SpreadsheetError(f"{path.name}: expected one worksheet, found {len(sheets)}")
    name, rows = sheets[0]

    def filled(r: list[str]) -> list[str]:
        return [c for c in r if c.strip()]

    h = next((i for i, r in enumerate(rows) if len(filled(r)) >= 2), None)
    if h is None:
        raise SpreadsheetError(f"{path.name}: no header row")
    header = [_tidy(c) for c in rows[h]]
    start = h + 1
    if start < len(rows) and filled(rows[start]) and all(c.strip().startswith("(") for c in filled(rows[start])):
        for i, sub in enumerate(rows[start]):
            if sub.strip() and i < len(header):
                header[i] = f"{header[i]} {_tidy(sub)}"
        start += 1
    end = len(rows)
    while end > start and len(filled(rows[end - 1])) <= 1:
        end -= 1
    width = len(header)
    body = []
    for r in rows[start:end]:
        if len(r) > width and any(c.strip() for c in r[width:]):
            raise SpreadsheetError(f"{path.name}: a data row wider than its header")
        body.append(tuple((r + [""] * width)[:width]))
    return Table(
        sheet=name,
        title=tuple(" ".join(filled(r)) for r in rows[:h]),
        header=tuple(header),
        rows=tuple(body),
        footer=tuple(" ".join(filled(r)) for r in rows[end:] if filled(r)),
    )
