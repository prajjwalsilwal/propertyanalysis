"""Minimal XLSX (Office Open XML) table reader. No third-party spreadsheet library."""

from __future__ import annotations

import zipfile
from collections.abc import Callable
from io import BytesIO
from xml.etree import ElementTree

from deal_engine.errors import UnexpectedPayloadError

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

KeepRow = Callable[[dict[str, str]], bool]


def parse_xlsx_table(blob: bytes, keep: KeepRow | None = None) -> list[dict[str, str]]:
    """Return rows of the first worksheet as header-keyed dicts."""
    try:
        archive = zipfile.ZipFile(BytesIO(blob))
    except zipfile.BadZipFile as exc:
        raise UnexpectedPayloadError("xlsx payload was not a zip") from exc
    with archive:
        strings = _shared_strings(archive)
        sheet_path = _first_sheet_path(archive)
        try:
            sheet = archive.open(sheet_path)
        except KeyError as exc:
            raise UnexpectedPayloadError(f"xlsx missing worksheet {sheet_path}") from exc
        header: list[str] | None = None
        records: list[dict[str, str]] = []
        with sheet:
            for _event, elem in ElementTree.iterparse(sheet, events=("end",)):
                if elem.tag != f"{_NS}row":
                    continue
                filled = _row_values(elem, strings)
                if filled:
                    if header is None:
                        header = filled
                    else:
                        padded = filled + [""] * (len(header) - len(filled))
                        record = {header[i]: padded[i] for i in range(len(header)) if header[i]}
                        if keep is None or keep(record):
                            records.append(record)
                elem.clear()
        if header is None:
            raise UnexpectedPayloadError("xlsx worksheet had no rows")
        return records


def parse_xls_table(blob: bytes, keep: KeepRow | None = None) -> list[dict[str, str]]:
    """Return rows of the first BIFF8 worksheet as header-keyed dicts."""
    import xlrd

    try:
        book = xlrd.open_workbook(file_contents=blob)
    except xlrd.XLRDError as exc:
        raise UnexpectedPayloadError(f"xls payload could not be read: {exc}") from exc
    sheet = book.sheet_by_index(0)
    if sheet.nrows < 2:
        raise UnexpectedPayloadError("xls worksheet had no data rows")
    headers = [_stringify_xls_cell(sheet.cell_value(0, col), book.datemode) for col in range(sheet.ncols)]
    records: list[dict[str, str]] = []
    for row_idx in range(1, sheet.nrows):
        record: dict[str, str] = {}
        for col, header in enumerate(headers):
            if not header:
                continue
            record[header] = _stringify_xls_cell(sheet.cell_value(row_idx, col), book.datemode)
        if keep is None or keep(record):
            records.append(record)
    return records


def parse_spreadsheet_table(blob: bytes, keep: KeepRow | None = None) -> list[dict[str, str]]:
    """xlsx (PK zip) or OLE .xls."""
    if blob[:2] == b"PK":
        return parse_xlsx_table(blob, keep=keep)
    if blob[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return parse_xls_table(blob, keep=keep)
    raise UnexpectedPayloadError("spreadsheet payload was neither xlsx nor xls")


def _row_values(row_el: ElementTree.Element, strings: list[str]) -> list[str]:
    by_col: dict[str, str] = {}
    for cell in row_el.findall(f"{_NS}c"):
        ref = cell.get("r") or ""
        col = "".join(ch for ch in ref if ch.isalpha())
        by_col[col] = _cell_text(cell, strings)
    if not by_col:
        return []
    max_idx = max(_col_index(k) for k in by_col)
    return [by_col.get(_index_to_col(i), "") for i in range(max_idx + 1)]


def _stringify_xls_cell(value: object, datemode: int) -> str:
    import xlrd

    if value is None:
        return ""
    if isinstance(value, float):
        if 20000 < value < 80000:
            try:
                parsed = xlrd.xldate_as_datetime(value, datemode)
                return str(parsed.date().isoformat())
            except Exception:
                pass
        if value.is_integer():
            return str(int(value))
        return str(value)
    return str(value).strip()


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        handle = archive.open("xl/sharedStrings.xml")
    except KeyError:
        return []
    out: list[str] = []
    with handle:
        for _event, elem in ElementTree.iterparse(handle, events=("end",)):
            if elem.tag != f"{_NS}si":
                continue
            out.append("".join(node.text or "" for node in elem.iter(f"{_NS}t")))
            elem.clear()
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
