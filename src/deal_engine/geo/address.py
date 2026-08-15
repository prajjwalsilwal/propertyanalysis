"""Normalize and compare subject addresses so the wrong parcel cannot silently attach."""

from __future__ import annotations

import re

from deal_engine.errors import AddressMismatchError

_WS = re.compile(r"\s+")


def normalize_address(address: str) -> str:
    return _WS.sub(" ", address.strip()).casefold()


def require_same_address(deal_address: str, snapshot_address: str) -> None:
    if normalize_address(deal_address) != normalize_address(snapshot_address):
        raise AddressMismatchError(deal_address, snapshot_address)
