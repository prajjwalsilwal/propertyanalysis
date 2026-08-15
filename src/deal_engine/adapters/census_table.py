"""Shared Census JSON-table parser. Unexpected shapes raise; never coerce extra columns away silently."""

from __future__ import annotations

from deal_engine.errors import UnexpectedPayloadError


def parse_census_table(raw: object) -> list[dict[str, str]]:
    if not isinstance(raw, list) or not raw:
        raise UnexpectedPayloadError("Census API returned a non-list or empty payload")
    header_row = raw[0]
    if not isinstance(header_row, list) or not header_row:
        raise UnexpectedPayloadError("Census API header is not a list")
    header: list[str] = []
    for item in header_row:
        if not isinstance(item, str):
            raise UnexpectedPayloadError("Census API header contains a non-string")
        header.append(item)
    parsed: list[dict[str, str]] = []
    for row in raw[1:]:
        if not isinstance(row, list) or len(row) != len(header):
            raise UnexpectedPayloadError("Census API row does not match header")
        record: dict[str, str] = {}
        for key, value in zip(header, row, strict=True):
            if value is None:
                record[key] = ""
            else:
                record[key] = str(value)
        parsed.append(record)
    return parsed
