"""HUD USER Fair Market Rents and Income Limits. FMR has a public FY workbook fallback."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from deal_engine.constants import (
    HUD_API_SMOKE_ENTITY,
    HUD_FMR_FY_YEAR,
    HUD_FMR_XLSX_URL,
    HUD_IL_XLSX_URL,
    HUD_MTSP_INCAVG_XLSX_URL,
    LIHTC_AMI_PERCENTS,
    MTSP_PERSONS,
)
from deal_engine.errors import AdapterBlockedError, CredentialRequiredError, UnexpectedPayloadError
from deal_engine.http_client import request_with_retry
from deal_engine.types import GeoKeySet, MetricDef, Observation, SmokeResult, SourceDef
from deal_engine.xlsx import parse_xlsx_table

HUD_SIGNUP = "https://www.huduser.gov/hudapi/public/register"
HUD_FMR = "https://www.huduser.gov/hudapi/public/fmr/data"
HUD_IL = "https://www.huduser.gov/hudapi/public/il/data"


def hud_entity_id(state_fips: str, county_fips: str, *, kind: str = "county") -> str:
    """HUD USER entity id. County = {state}{county3}99999. Metro = METRO{cbsa}M{cbsa}."""
    state = "".join(ch for ch in state_fips if ch.isdigit()).zfill(2)
    digits = "".join(ch for ch in county_fips if ch.isdigit())
    if kind == "metro":
        cbsa = digits[-5:].zfill(5) if len(digits) >= 5 else digits.zfill(5)
        return f"METRO{cbsa}M{cbsa}"
    if len(digits) >= 5 and digits[:2] == state:
        county3 = digits[-3:].zfill(3)
    else:
        county3 = digits[-3:].zfill(3)
    return f"{state}{county3}99999"


class _HudEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: dict[str, Any]


def _need_token(code: str, token: str) -> None:
    if not token:
        raise CredentialRequiredError(code, "HUD_USER_TOKEN", HUD_SIGNUP)


class HudFmrAdapter:
    code = "hud_fmr"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="hud_fmr",
        name="HUD Fair Market Rents",
        tier="A",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=90,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="fmr_0br", name="FMR efficiency", unit="usd", description="HUD Fair Market Rent, 0-bedroom."),
        MetricDef(code="fmr_1br", name="FMR 1-bedroom", unit="usd", description="HUD Fair Market Rent, 1-bedroom."),
        MetricDef(code="fmr_2br", name="FMR 2-bedroom", unit="usd", description="HUD Fair Market Rent, 2-bedroom."),
        MetricDef(code="fmr_3br", name="FMR 3-bedroom", unit="usd", description="HUD Fair Market Rent, 3-bedroom."),
        MetricDef(code="fmr_4br", name="FMR 4-bedroom", unit="usd", description="HUD Fair Market Rent, 4-bedroom."),
    )

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self._client = client
        self._token = token

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def _url(self, entity_id: str) -> str:
        return f"{HUD_FMR}/{entity_id}"

    def _entity_for(self, geo: GeoKeySet) -> str:
        return hud_entity_id(geo.state, geo.county)

    async def smoke_test(self) -> SmokeResult:
        if self._token:
            url = self._url(HUD_API_SMOKE_ENTITY)
            try:
                response = await request_with_retry(self._client, "GET", url, headers=self._headers())
            except httpx.HTTPError as exc:
                return SmokeResult(ok=False, status="FAILED", detail=str(exc))
            if response.status_code == 200:
                return SmokeResult(ok=True, status="SUCCESS", detail="HUD FMR reachable", http_status=200)
        try:
            response = await request_with_retry(self._client, "GET", HUD_FMR_XLSX_URL)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"HTTP {response.status_code} {HUD_FMR_XLSX_URL}",
                http_status=response.status_code,
            )
        return SmokeResult(ok=True, status="SUCCESS", detail="HUD FMR public workbook reachable", http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if self._token:
            try:
                async for obs in self._fetch_api(geo):
                    yield obs
                return
            except AdapterBlockedError:
                pass
        async for obs in self._fetch_xlsx(geo):
            yield obs

    async def _fetch_api(self, geo: GeoKeySet) -> AsyncIterator[Observation]:
        _need_token(self.code, self._token)
        url = self._url(self._entity_for(geo))
        response = await request_with_retry(self._client, "GET", url, headers=self._headers())
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            envelope = _HudEnvelope.model_validate(response.json())
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        basic = envelope.data.get("basicdata")
        if not isinstance(basic, dict):
            basic = envelope.data
        mapping = {
            "Efficiency": "fmr_0br",
            "One-Bedroom": "fmr_1br",
            "Two-Bedroom": "fmr_2br",
            "Three-Bedroom": "fmr_3br",
            "Four-Bedroom": "fmr_4br",
        }
        year_raw = basic.get("year") or basic.get("Year")
        try:
            year = int(str(year_raw))
        except (TypeError, ValueError):
            year = date.today().year
        yielded = 0
        for hud_key, metric_code in mapping.items():
            raw = basic.get(hud_key)
            if raw is None:
                continue
            try:
                value = Decimal(str(raw))
            except (InvalidOperation, ValueError) as exc:
                raise UnexpectedPayloadError(f"non-numeric FMR {hud_key}: {raw!r}") from exc
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code=metric_code,
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=value,
                vintage=str(year),
                retrieval_url=url,
            )
            yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"HUD FMR payload had no bedroom rents {url}")

    async def _fetch_xlsx(self, geo: GeoKeySet) -> AsyncIterator[Observation]:
        response = await request_with_retry(self._client, "GET", HUD_FMR_XLSX_URL)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {HUD_FMR_XLSX_URL}")
        records = parse_xlsx_table(response.content)
        row = _fmr_row_for_county(records, geo.county)
        if row is None:
            raise AdapterBlockedError(self.code, f"FY FMR workbook had no county {geo.county}")
        mapping = (
            ("fmr_0", "fmr_0br"),
            ("fmr_1", "fmr_1br"),
            ("fmr_2", "fmr_2br"),
            ("fmr_3", "fmr_3br"),
            ("fmr_4", "fmr_4br"),
        )
        year = HUD_FMR_FY_YEAR
        yielded = 0
        for col, metric_code in mapping:
            raw = row.get(col, "").strip()
            if not raw:
                continue
            try:
                value = Decimal(raw)
            except (InvalidOperation, ValueError) as exc:
                raise UnexpectedPayloadError(f"non-numeric FMR {col}: {raw!r}") from exc
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county") or row.get("countyname"),
                metric_code=metric_code,
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=value,
                vintage=f"FY{year}",
                retrieval_url=HUD_FMR_XLSX_URL,
            )
            yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"FY FMR workbook row had no bedroom rents {HUD_FMR_XLSX_URL}")


def _fmr_row_for_county(records: list[dict[str, str]], county_fips: str) -> dict[str, str] | None:
    for row in records:
        fips = row.get("fips", "").strip()
        if fips.startswith(county_fips):
            return row
    return None


class HudIlAdapter:
    code = "hud_il"
    tier: Literal["A", "B", "C", "D"] = "A"
    supported_geo_types = frozenset({"county"})
    source = SourceDef(
        code="hud_il",
        name="HUD Income Limits",
        tier="A",
        base_url="https://www.huduser.gov",
        cadence="annual",
        typical_lag_days=90,
    )
    metrics: Sequence[MetricDef] = (
        MetricDef(code="il_median_family", name="HUD median family income", unit="usd", description="HUD median family income for the area."),
        MetricDef(code="il_50pct_4person", name="HUD 50% AMI 4-person", unit="usd", description="Very low income limit, 4-person household."),
        MetricDef(
            code="mtsp_income_limit",
            name="MTSP income limit (AMI x household size)",
            unit="usd",
            description=(
                "Published Multifamily Tax Subsidy Project income limit. value_text is "
                "{ami}:{persons} (50/60/80 AMI, 1-8 persons) from the FY MTSP "
                "income-averaging workbook. Source of truth for LIHTC max rent; "
                "Section 8 limits can diverge under hold-harmless."
            ),
        ),
    )

    def __init__(self, client: httpx.AsyncClient, token: str) -> None:
        self._client = client
        self._token = token

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def _url(self, entity_id: str) -> str:
        return f"{HUD_IL}/{entity_id}"

    def _entity_for(self, geo: GeoKeySet) -> str:
        return hud_entity_id(geo.state, geo.county)

    async def smoke_test(self) -> SmokeResult:
        mtsp = await self._smoke_url(HUD_MTSP_INCAVG_XLSX_URL, "HUD MTSP workbook reachable")
        if not mtsp.ok:
            return mtsp
        if self._token:
            url = self._url(HUD_API_SMOKE_ENTITY)
            try:
                response = await request_with_retry(self._client, "GET", url, headers=self._headers())
            except httpx.HTTPError as exc:
                return SmokeResult(ok=False, status="FAILED", detail=str(exc))
            if response.status_code == 200:
                return SmokeResult(ok=True, status="SUCCESS", detail="HUD IL reachable", http_status=200)
        return await self._smoke_url(HUD_IL_XLSX_URL, "HUD IL public workbook reachable")

    async def _smoke_url(self, url: str, ok_detail: str) -> SmokeResult:
        try:
            response = await request_with_retry(self._client, "GET", url)
        except httpx.HTTPError as exc:
            return SmokeResult(ok=False, status="FAILED", detail=str(exc))
        if response.status_code != 200:
            return SmokeResult(
                ok=False,
                status="BLOCKED_EXTERNAL",
                detail=f"HTTP {response.status_code} {url}",
                http_status=response.status_code,
            )
        return SmokeResult(ok=True, status="SUCCESS", detail=ok_detail, http_status=200)

    async def fetch(self, geo: GeoKeySet, since: date | None) -> AsyncIterator[Observation]:
        _ = since
        if self._token:
            try:
                async for obs in self._fetch_api(geo):
                    yield obs
            except AdapterBlockedError:
                async for obs in self._fetch_xlsx(geo):
                    yield obs
        else:
            async for obs in self._fetch_xlsx(geo):
                yield obs
        async for obs in self._fetch_mtsp(geo):
            yield obs

    async def _fetch_api(self, geo: GeoKeySet) -> AsyncIterator[Observation]:
        _need_token(self.code, self._token)
        url = self._url(self._entity_for(geo))
        response = await request_with_retry(self._client, "GET", url, headers=self._headers())
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {url}")
        try:
            envelope = _HudEnvelope.model_validate(response.json())
        except ValidationError as exc:
            raise UnexpectedPayloadError(str(exc)) from exc
        data = envelope.data
        year_raw = data.get("year") or data.get("Year")
        try:
            year = int(str(year_raw))
        except (TypeError, ValueError):
            year = date.today().year
        pairs = (
            ("median_income", "il_median_family"),
            ("very_low", "il_50pct_4person"),
            ("il50_p4", "il_50pct_4person"),
        )
        yielded = 0
        seen: set[str] = set()
        for key, metric_code in pairs:
            if metric_code in seen:
                continue
            raw = data.get(key)
            if raw is None and isinstance(data.get("veryLow"), dict):
                raw = data["veryLow"].get("il50_p4")
            if raw is None:
                continue
            try:
                value = Decimal(str(raw))
            except (InvalidOperation, ValueError) as exc:
                raise UnexpectedPayloadError(f"non-numeric IL {key}: {raw!r}") from exc
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county"),
                metric_code=metric_code,
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=value,
                vintage=str(year),
                retrieval_url=url,
            )
            seen.add(metric_code)
            yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"HUD IL payload had no income limits {url}")

    async def _fetch_xlsx(self, geo: GeoKeySet) -> AsyncIterator[Observation]:
        response = await request_with_retry(self._client, "GET", HUD_IL_XLSX_URL)
        if response.status_code != 200:
            raise AdapterBlockedError(self.code, f"HTTP {response.status_code} {HUD_IL_XLSX_URL}")
        records = parse_xlsx_table(response.content)
        row = _il_row_for_county(records, geo.county)
        if row is None:
            raise AdapterBlockedError(self.code, f"FY IL workbook had no county {geo.county}")
        year = HUD_FMR_FY_YEAR
        mapping = (
            (f"median{HUD_FMR_FY_YEAR}", "il_median_family"),
            ("l50_4", "il_50pct_4person"),
        )
        yielded = 0
        for col, metric_code in mapping:
            raw = row.get(col, "").strip()
            if not raw:
                continue
            try:
                value = Decimal(raw)
            except (InvalidOperation, ValueError) as exc:
                raise UnexpectedPayloadError(f"non-numeric IL {col}: {raw!r}") from exc
            yield Observation(
                geo_type="county",
                geo_code=geo.county,
                geo_name=geo.names.get("county") or row.get("County_Name"),
                metric_code=metric_code,
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                value=value,
                vintage=f"FY{year}",
                retrieval_url=HUD_IL_XLSX_URL,
            )
            yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(self.code, f"FY IL workbook row had no income limits {HUD_IL_XLSX_URL}")

    async def _fetch_mtsp(self, geo: GeoKeySet) -> AsyncIterator[Observation]:
        response = await request_with_retry(self._client, "GET", HUD_MTSP_INCAVG_XLSX_URL)
        if response.status_code != 200:
            raise AdapterBlockedError(
                self.code, f"HTTP {response.status_code} {HUD_MTSP_INCAVG_XLSX_URL}"
            )
        records = parse_xlsx_table(response.content)
        row = _il_row_for_county(records, geo.county)
        if row is None:
            raise AdapterBlockedError(self.code, f"FY MTSP workbook had no county {geo.county}")
        year = HUD_FMR_FY_YEAR
        fy2 = f"{year % 100:02d}"
        prefixes = {
            50: f"lim50_{fy2}p",
            60: f"lim60_{fy2}p",
            80: f"lim80_ia_{fy2}p",
        }
        yielded = 0
        for ami in LIHTC_AMI_PERCENTS:
            prefix = prefixes[ami]
            for persons in MTSP_PERSONS:
                raw = _row_get_ci(row, f"{prefix}{persons}")
                if not raw:
                    continue
                try:
                    value = Decimal(raw)
                except (InvalidOperation, ValueError) as exc:
                    raise UnexpectedPayloadError(
                        f"non-numeric MTSP {ami}% {persons}p: {raw!r}"
                    ) from exc
                yield Observation(
                    geo_type="county",
                    geo_code=geo.county,
                    geo_name=geo.names.get("county") or _row_get_ci(row, "County_Name"),
                    metric_code="mtsp_income_limit",
                    period_start=date(year, 1, 1),
                    period_end=date(year, 12, 31),
                    value=value,
                    value_text=f"{ami}:{persons}",
                    vintage=f"FY{year}:{ami}:{persons}",
                    retrieval_url=HUD_MTSP_INCAVG_XLSX_URL,
                )
                yielded += 1
        if yielded == 0:
            raise AdapterBlockedError(
                self.code, f"FY MTSP workbook row had no income limits {HUD_MTSP_INCAVG_XLSX_URL}"
            )


def _row_get_ci(row: dict[str, str], key: str) -> str:
    if key in row:
        return row[key].strip()
    folded = {name.casefold(): value for name, value in row.items()}
    return folded.get(key.casefold(), "").strip()


def _il_row_for_county(records: list[dict[str, str]], county_fips: str) -> dict[str, str] | None:
    for row in records:
        fips = row.get("fips", "").strip()
        if fips.startswith(county_fips):
            return row
    return None
