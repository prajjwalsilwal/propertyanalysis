"""In-memory deal store. A saved deal snapshots market metrics; it never live-joins."""

from __future__ import annotations

from decimal import Decimal

from deal_engine.underwrite.model import Deal
from deal_engine.underwrite.peppermill import peppermill_deal
from deal_engine.underwrite.provenance import FieldValue

_DEALS: dict[str, Deal] = {}


def reset_store() -> None:
    _DEALS.clear()
    _DEALS["peppermill"] = peppermill_deal()


def get_deal(deal_id: str) -> Deal | None:
    if not _DEALS:
        reset_store()
    return _DEALS.get(deal_id)


def list_deal_ids() -> list[tuple[str, Deal]]:
    if not _DEALS:
        reset_store()
    return list(_DEALS.items())


def put_deal(deal_id: str, deal: Deal) -> Deal:
    if not _DEALS:
        reset_store()
    _DEALS[deal_id] = deal
    return deal


def patch_purchase_price(deal_id: str, price: Decimal) -> Deal | None:
    deal = get_deal(deal_id)
    if deal is None:
        return None
    field: FieldValue = deal.purchase_price
    updated = deal.model_copy(
        update={
            "purchase_price": FieldValue(
                value=price,
                status=field.status,
                source=field.source,
                as_of=field.as_of,
                entered_by=field.entered_by,
            )
        }
    )
    return put_deal(deal_id, updated)
