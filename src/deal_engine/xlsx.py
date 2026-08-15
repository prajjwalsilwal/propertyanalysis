"""Minimal XLSX (Office Open XML) table reader. No third-party spreadsheet library."""

from __future__ import annotations

import zipfile
from io import BytesIO
from xml.etree import ElementTree

from deal_engine.errors import UnexpectedPayloadError

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def parse_xlsx_table(blob: bytes) -> list[dict[str, str]]:
    """Return rows of the first worksheet as header-keyed dicts."""
    try:
        archive = zipfile.ZipFile(BytesIO(blob))
    except zipfile.BadZipFile as exc:
        raise UnexpectedPayloadError("xlsx payload was not a zip") from exc
    strings = _shared_strings(archive)
    sheet_path = _first_sheet_path(archive)
    try:
        root = ElementTree.fromstring(archive.read(sheet_path))
    except KeyError as exc:
        raise UnexpectedPayloadError(f"xlsx missing worksheet {sheet_path}") from exc
    rows: list[list[str]] = []
    for row_el in root.findall(f"{_NS}sheetData/{_NS}row"):
        by_col: dict[str, str] = {}
        for cell in row_el.findall(f"{_NS}c"):
            ref = cell.get("r") or ""
            col = "".join(ch for ch in ref if ch.isalpha())
            by_col[col] = _cell_text(cell, strings)
        if not by_col:
            continue
        max_idx = max(_col_index(k) for k in by_col)
        filled = [by_col.get(_index_to_col(i), "") for i in range(max_idx + 1)]
        rows.append(filled)
    if not rows:
        raise UnexpectedPayloadError("xlsx worksheet had no rows")
    header = rows[0]
    records: list[dict[str, str]] = []
    for values in rows[1:]:
        padded = values + [""] * (len(header) - len(values))
        records.append({header[i]: padded[i] for i in range(len(header)) if header[i]})
    return records


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        raw = archive.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ElementTree.fromstring(raw)
    out: list[str] = []
    for si in root.findall(f"{_NS}si"):
        out.append("".join(node.text or "" for node in si.iter(f"{_NS}t")))
    return out


def _first_sheet_path(archive: zipfile.ZipFile) -> str:
    names = [name for name in archive.namelist() if name.startswith("xl/worksheets/sheet")]
    if not names:
        raise UnexpectedPayloadError("xlsx had no worksheets")
    return sorted(names)[0]


def _cell_text(cell: ElementTree.Element, strings: list[str]) -> str:
    cell_type = cell.get("t")
    if cell_type == "s":
        value_el = cell.find(f"{_NS}v")
        if value_el is None or value_el.text is None:
            return ""
        try:
            return strings[int(value_el.text)]
        except (IndexError, ValueError) as exc:
            raise UnexpectedPayloadError(f"xlsx shared-string index invalid: {value_el.text!r}") from exc
    if cell_type == "inlineStr":
        return "".join(node.text or "" for node in cell.iter(f"{_NS}t"))
    value_el = cell.find(f"{_NS}v")
    if value_el is None or value_el.text is None:
        return ""
    return value_el.text


def _col_index(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def _index_to_col(index: int) -> str:
    n = index + 1
    letters: list[str] = []
    while n:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))
