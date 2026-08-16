"""Every deal input is ASSUMED until explicitly verified with a source and date."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator


class InputStatus(StrEnum):
    ASSUMED = "ASSUMED"
    ASSERTED_UNVERIFIED = "ASSERTED_UNVERIFIED"
    ESTIMATED = "ESTIMATED"
    VERIFIED = "VERIFIED"
    SUBJECTIVE = "SUBJECTIVE"


class FieldValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: Any
    status: InputStatus = InputStatus.ASSUMED
    source: str | None = None
    as_of: date | None = None
    entered_by: str | None = None

    @model_validator(mode="after")
    def verified_needs_source_and_date(self) -> FieldValue:
        if self.status is InputStatus.VERIFIED and (not self.source or self.as_of is None):
            msg = "VERIFIED requires source and as_of"
            raise ValueError(msg)
        return self


def assumed(value: Any) -> FieldValue:
    return FieldValue(value=value, status=InputStatus.ASSUMED)


def asserted_unverified(value: Any, *, entered_by: str) -> FieldValue:
    """Human typed a number; no supporting document was checked."""
    return FieldValue(
        value=value,
        status=InputStatus.ASSERTED_UNVERIFIED,
        source="user analysis input",
        entered_by=entered_by,
    )


def subjective(value: Any) -> FieldValue:
    """Broker opinion. Cannot be promoted to VERIFIED."""
    return FieldValue(value=value, status=InputStatus.SUBJECTIVE)


def estimated(value: Any, *, source: str, as_of: date, entered_by: str | None = None) -> FieldValue:
    return FieldValue(
        value=value,
        status=InputStatus.ESTIMATED,
        source=source,
        as_of=as_of,
        entered_by=entered_by,
    )


def verified(value: Any, *, source: str, as_of: date, entered_by: str | None = None) -> FieldValue:
    return FieldValue(
        value=value,
        status=InputStatus.VERIFIED,
        source=source,
        as_of=as_of,
        entered_by=entered_by,
    )


def promote(
    field: FieldValue,
    *,
    status: InputStatus,
    source: str,
    as_of: date,
    entered_by: str,
) -> FieldValue:
    """Status never increases without an explicit source. Downgrades are allowed."""
    if field.status is InputStatus.SUBJECTIVE and status is InputStatus.VERIFIED:
        msg = "SUBJECTIVE fields cannot be VERIFIED"
        raise ValueError(msg)
    if status is InputStatus.VERIFIED and (not source or as_of is None):
        msg = "VERIFIED requires source and as_of"
        raise ValueError(msg)
    rank = {
        InputStatus.ASSUMED: 0,
        InputStatus.ASSERTED_UNVERIFIED: 1,
        InputStatus.ESTIMATED: 2,
        InputStatus.SUBJECTIVE: 2,
        InputStatus.VERIFIED: 3,
    }
    if rank[status] > rank[field.status] and not source:
        msg = "cannot raise verification status without a source"
        raise ValueError(msg)
    return FieldValue(
        value=field.value,
        status=status,
        source=source,
        as_of=as_of,
        entered_by=entered_by,
    )
