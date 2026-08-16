"""Manual VERIFIED parcel facts and comps. Five provenance fields required. Never invent."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator

PARCEL_FIELD_CODES: tuple[str, ...] = (
    "parcel_id",
    "assessed_value_total",
    "assessed_land",
    "assessed_improvement",
    "lot_size_acres",
    "zoning",
    "current_tax_bill",
    "last_sale_date",
    "last_sale_price",
    "legal_description",
    "lura_recorded",
    "lura_document_ref",
)

PROVENANCE_FIELDS: tuple[str, ...] = ("source_url", "source_name", "retrieved_date", "entered_by")


class ParcelFactIn(BaseModel):
    field_code: str
    value: str
    source_url: HttpUrl
    source_name: str
    retrieved_date: date
    entered_by: str

    @field_validator("field_code")
    @classmethod
    def known_field(cls, value: str) -> str:
        if value not in PARCEL_FIELD_CODES:
            msg = f"unknown parcel field_code: {value}"
            raise ValueError(msg)
        return value

    @field_validator("source_name", "entered_by", "value")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            msg = "provenance fields cannot be blank"
            raise ValueError(msg)
        return value.strip()


class ParcelFactsBody(BaseModel):
    facts: list[ParcelFactIn] = Field(default_factory=list)


class CompSaleIn(BaseModel):
    address: str
    sale_date: date
    sale_price: Decimal
    units: int
    year_built: int | None = None
    price_per_unit: Decimal | None = None
    noi: Decimal | None = None
    source_url: HttpUrl
    source_name: str
    retrieved_date: date
    entered_by: str

    @field_validator("address", "source_name", "entered_by")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            msg = "provenance fields cannot be blank"
            raise ValueError(msg)
        return value.strip()


class CompSurveyIn(BaseModel):
    name: str
    address: str
    units: int | None = None
    year_built: int | None = None
    rent_studio: Decimal | None = None
    rent_1br: Decimal | None = None
    rent_2br: Decimal | None = None
    rent_3br: Decimal | None = None
    concessions: str | None = None
    occupancy: Decimal | None = None
    survey_date: date
    source_url: HttpUrl
    source_name: str
    retrieved_date: date
    entered_by: str

    @field_validator("name", "address", "source_name", "entered_by")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            msg = "provenance fields cannot be blank"
            raise ValueError(msg)
        return value.strip()

    @model_validator(mode="after")
    def at_least_one_rent(self) -> CompSurveyIn:
        rents = (self.rent_studio, self.rent_1br, self.rent_2br, self.rent_3br)
        if all(item is None for item in rents):
            msg = "at least one bedroom rent is required"
            raise ValueError(msg)
        return self


def fact_as_dict(fact: ParcelFactIn) -> dict[str, Any]:
    return {
        "field_code": fact.field_code,
        "value": fact.value,
        "source_url": str(fact.source_url),
        "source_name": fact.source_name,
        "retrieved_date": fact.retrieved_date.isoformat(),
        "entered_by": fact.entered_by,
    }


def comp_as_dict(comp: CompSaleIn) -> dict[str, Any]:
    ppu = comp.price_per_unit
    if ppu is None and comp.units:
        ppu = (comp.sale_price / Decimal(comp.units)).quantize(Decimal("1"))
    return {
        "address": comp.address,
        "sale_date": comp.sale_date.isoformat(),
        "sale_price": str(comp.sale_price),
        "units": comp.units,
        "year_built": comp.year_built,
        "price_per_unit": None if ppu is None else str(ppu),
        "noi": None if comp.noi is None else str(comp.noi),
        "source_url": str(comp.source_url),
        "source_name": comp.source_name,
        "retrieved_date": comp.retrieved_date.isoformat(),
        "entered_by": comp.entered_by,
    }


def survey_as_dict(survey: CompSurveyIn) -> dict[str, Any]:
    return {
        "name": survey.name,
        "address": survey.address,
        "units": survey.units,
        "year_built": survey.year_built,
        "rent_studio": None if survey.rent_studio is None else str(survey.rent_studio),
        "rent_1br": None if survey.rent_1br is None else str(survey.rent_1br),
        "rent_2br": None if survey.rent_2br is None else str(survey.rent_2br),
        "rent_3br": None if survey.rent_3br is None else str(survey.rent_3br),
        "concessions": survey.concessions,
        "occupancy": None if survey.occupancy is None else str(survey.occupancy),
        "survey_date": survey.survey_date.isoformat(),
        "source_url": str(survey.source_url),
        "source_name": survey.source_name,
        "retrieved_date": survey.retrieved_date.isoformat(),
        "entered_by": survey.entered_by,
    }


def lura_recorded_value(facts: list[dict[str, Any]]) -> bool | None:
    for fact in facts:
        if fact.get("field_code") != "lura_recorded":
            continue
        raw = str(fact.get("value") or "").strip().lower()
        if raw in {"true", "t", "1", "yes", "y"}:
            return True
        if raw in {"false", "f", "0", "no", "n"}:
            return False
    return None


def parcel_observations(facts: list[dict[str, Any]], *, subject_address: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for fact in facts:
        rows.append(
            {
                "metric_code": fact["field_code"],
                "geo_type": "parcel",
                "geo_code": "subject",
                "value": fact["value"],
                "moe": None,
                "vintage": "parcel_manual",
                "retrieved_at": f"{fact['retrieved_date']}T00:00:00+00:00",
                "retrieval_url": fact["source_url"],
                "source_code": "parcel_manual",
                "source_name": fact["source_name"],
                "entered_by": fact["entered_by"],
                "subject_address": subject_address,
            }
        )
    return rows


def derived_parcel_observations(
    facts: list[dict[str, Any]],
    comps: list[dict[str, Any]],
    *,
    asking_price: Decimal | None,
    units: int | None,
    subject_address: str,
) -> list[dict[str, Any]]:
    by_code = {str(fact["field_code"]): fact for fact in facts}
    rows: list[dict[str, Any]] = []
    assessed = _decimal(by_code.get("assessed_value_total", {}).get("value"))
    if asking_price is not None and assessed is not None and assessed > 0:
        ratio = asking_price / assessed
        src = by_code["assessed_value_total"]
        rows.append(
            _derived_row(
                "price_to_assessed_ratio",
                str(ratio.quantize(Decimal("0.01"))),
                src,
                subject_address,
            )
        )
    tax_bill = _decimal(by_code.get("current_tax_bill", {}).get("value"))
    if asking_price is not None and assessed is not None and assessed > 0 and tax_bill is not None:
        millage = tax_bill / assessed
        estimated_bill = millage * asking_price
        delta = estimated_bill - tax_bill
        src = by_code["current_tax_bill"]
        rows.append(
            _derived_row("estimated_tax_bill_at_ask", str(estimated_bill.quantize(Decimal("1"))), src, subject_address)
        )
        rows.append(_derived_row("tax_bill_delta_at_ask", str(delta.quantize(Decimal("1"))), src, subject_address))
    ppus: list[Decimal] = []
    for comp in comps:
        raw = comp.get("price_per_unit")
        amount = _decimal(raw)
        if amount is None and comp.get("sale_price") and comp.get("units"):
            amount = _decimal(comp["sale_price"])
            units_n = int(comp["units"])
            if amount is not None and units_n:
                amount = amount / Decimal(units_n)
        if amount is not None:
            ppus.append(amount)
    if asking_price is not None and units and ppus:
        ask_ppu = asking_price / Decimal(units)
        p75 = _percentile_75(ppus)
        rows.append(
            {
                "metric_code": "comp_ppu_p75",
                "geo_type": "parcel",
                "geo_code": "subject",
                "value": str(p75.quantize(Decimal("1"))),
                "moe": None,
                "vintage": "parcel_manual",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": str(comps[0]["source_url"]),
                "source_code": "parcel_manual",
                "subject_address": subject_address,
            }
        )
        rows.append(
            {
                "metric_code": "ask_ppu",
                "geo_type": "parcel",
                "geo_code": "subject",
                "value": str(ask_ppu.quantize(Decimal("1"))),
                "moe": None,
                "vintage": "parcel_manual",
                "retrieved_at": "2026-08-15T00:00:00+00:00",
                "retrieval_url": str(comps[0]["source_url"]),
                "source_code": "parcel_manual",
                "subject_address": subject_address,
            }
        )
    for comp in comps:
        noi = _decimal(comp.get("noi"))
        price = _decimal(comp.get("sale_price"))
        if noi is None or price is None or price <= 0:
            continue
        cap = noi / price
        rows.append(
            {
                "metric_code": "implied_cap_from_comps",
                "geo_type": "parcel",
                "geo_code": "subject",
                "value": str(cap.quantize(Decimal("0.0001"))),
                "moe": None,
                "vintage": "parcel_manual",
                "retrieved_at": f"{comp['retrieved_date']}T00:00:00+00:00",
                "retrieval_url": str(comp["source_url"]),
                "source_code": "parcel_manual",
                "subject_address": subject_address,
            }
        )
        break
    return rows


def derived_survey_observations(
    surveys: list[dict[str, Any]],
    *,
    in_place_rent_2br: Decimal | None,
    subject_address: str,
) -> list[dict[str, Any]]:
    if not surveys:
        return []
    src = surveys[0]
    rows: list[dict[str, Any]] = []
    rents_2br: list[Decimal] = []
    occupancies: list[Decimal] = []
    for item in surveys:
        rent = _decimal(item.get("rent_2br"))
        if rent is not None:
            rents_2br.append(rent)
        occ = _decimal(item.get("occupancy"))
        if occ is not None:
            occupancies.append(occ)
    if in_place_rent_2br is not None and rents_2br:
        median = _median(rents_2br)
        rows.append(
            _derived_row("subject_rent_vs_comp_median", str(in_place_rent_2br - median), src, subject_address)
        )
    if occupancies:
        rows.append(_derived_row("comp_occupancy_median", str(_median(occupancies)), src, subject_address))
    conceded = 0
    for item in surveys:
        raw = str(item.get("concessions") or "").strip()
        if raw:
            conceded += 1
    prevalence = Decimal(conceded) / Decimal(len(surveys))
    rows.append(_derived_row("concession_prevalence", str(prevalence), src, subject_address))
    return rows


def _derived_row(metric: str, value: str, src: dict[str, Any], subject_address: str) -> dict[str, Any]:
    return {
        "metric_code": metric,
        "geo_type": "parcel",
        "geo_code": "subject",
        "value": value,
        "moe": None,
        "vintage": "parcel_manual",
        "retrieved_at": f"{src['retrieved_date']}T00:00:00+00:00",
        "retrieval_url": src["source_url"],
        "source_code": "parcel_manual",
        "source_name": src.get("source_name"),
        "entered_by": src.get("entered_by"),
        "subject_address": subject_address,
    }


def _decimal(raw: object) -> Decimal | None:
    if raw is None or raw == "":
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None


def _percentile_75(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    idx = int((len(ordered) - 1) * 0.75)
    return ordered[idx]


def _median(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / Decimal("2")
