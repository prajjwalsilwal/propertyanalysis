"""Deal domain model. NOI is never stored. Every input is provenanced."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from deal_engine.underwrite.provenance import FieldValue, InputStatus, assumed


class Strategy(StrEnum):
    ACQUISITION = "ACQUISITION"
    DEVELOPMENT = "DEVELOPMENT"


class LoanType(StrEnum):
    AGENCY = "AGENCY"
    BANK = "BANK"
    BRIDGE = "BRIDGE"
    SELLER = "SELLER"


class QuoteStatus(StrEnum):
    QUOTED = "QUOTED"
    ESTIMATED = "ESTIMATED"
    ABSENT = "ABSENT"


class InsuranceQuote(BaseModel):
    carrier: str | None = None
    premium: Decimal | None = None
    per_unit: Decimal | None = None
    named_storm_deductible_pct: Decimal | None = None
    rcv: Decimal | None = None
    effective_date: date | None = None
    quote_status: QuoteStatus = QuoteStatus.ABSENT


class OpexLine(BaseModel):
    code: str
    name: str
    current: FieldValue
    stabilized: FieldValue
    reduction_justification: str | None = None
    quote_status: QuoteStatus | None = None
    named_storm_deductible_pct: Decimal | None = None


REQUIRED_OPEX_CODES: tuple[str, ...] = (
    "taxes",
    "insurance",
    "payroll",
    "rm",
    "turnover",
    "utilities",
    "admin",
    "marketing",
    "management_fee",
    "replacement_reserves",
)

P1_FIELDS: tuple[str, ...] = (
    "purchase_price",
    "current_egi",
    "opex_line_items",
    "current_occupancy",
    "units",
)


class Deal(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: FieldValue
    address: FieldValue
    strategy: FieldValue
    units: FieldValue
    year_built: FieldValue
    property_class: FieldValue
    current_occupancy: FieldValue
    target_stabilized_occupancy: FieldValue
    driving_miles_from_base: FieldValue
    thesis: FieldValue
    target_resident: FieldValue
    management_plan: FieldValue
    reno_intensity: FieldValue
    reno_months: FieldValue
    hold_years: FieldValue
    sponsor_visits_month: FieldValue
    lp_capital: FieldValue
    purchase_price: FieldValue
    closing_costs: FieldValue
    reno_budget: FieldValue
    reserves: FieldValue
    current_egi: FieldValue
    stabilized_egi: FieldValue
    opex_line_items: list[OpexLine]
    loan_amount: FieldValue
    interest_rate: FieldValue
    amort_years: FieldValue
    io_months: FieldValue
    loan_type: FieldValue
    exit_cap: FieldValue
    selling_costs: FieldValue
    noi_growth: FieldValue
    sponsor_equity: FieldValue
    lp_equity: FieldValue
    cap_compression_justification: str | None = None
    hard_gate_answers: dict[str, FieldValue] = Field(default_factory=dict)
    scorecard: list[dict[str, Any]] = Field(default_factory=list)
    risks: list[dict[str, Any]] = Field(default_factory=list)
    market_snapshot_id: int | None = None
    market_snapshot_address: str | None = None
    asserted_noi: Decimal | None = None
    supply_pipeline_units: FieldValue = Field(default_factory=lambda: assumed(None))
    supply_delivered_12m: FieldValue = Field(default_factory=lambda: assumed(None))
    effective_age: FieldValue = Field(default_factory=lambda: assumed(None))
    roof_age: FieldValue = Field(default_factory=lambda: assumed(None))
    hvac_age: FieldValue = Field(default_factory=lambda: assumed(None))
    last_major_capex_year: FieldValue = Field(default_factory=lambda: assumed(None))
    systems_condition: FieldValue = Field(default_factory=lambda: assumed(None))
    amenity_parity_vs_comps: FieldValue = Field(default_factory=lambda: assumed(None))
    insurance_quote: InsuranceQuote = Field(default_factory=InsuranceQuote)
    in_place_rent_2br: FieldValue = Field(default_factory=lambda: assumed(None))

    @model_validator(mode="after")
    def opex_must_be_line_items(self) -> Deal:
        codes = {line.code for line in self.opex_line_items}
        missing = [code for code in REQUIRED_OPEX_CODES if code not in codes]
        if missing:
            msg = f"OpEx must be line items; missing {missing}"
            raise ValueError(msg)
        if self.property_class.status is InputStatus.VERIFIED:
            msg = "property_class is SUBJECTIVE and cannot be VERIFIED"
            raise ValueError(msg)
        return self
