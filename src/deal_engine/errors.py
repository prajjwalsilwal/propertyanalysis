from __future__ import annotations


class DealEngineError(Exception):
    """Base error for the engine. Never swallowed."""


class AdapterBlockedError(DealEngineError):
    """Source is unavailable or not authorized. Do not fabricate data."""

    def __init__(self, adapter: str, reason: str, *, status: str = "BLOCKED_EXTERNAL") -> None:
        super().__init__(f"{adapter}: {reason}")
        self.adapter = adapter
        self.reason = reason
        self.status = status


class CredentialRequiredError(AdapterBlockedError):
    def __init__(self, adapter: str, env_var: str, signup_url: str) -> None:
        super().__init__(
            adapter,
            f"missing {env_var}; signup: {signup_url}",
            status="BLOCKED_EXTERNAL",
        )
        self.env_var = env_var
        self.signup_url = signup_url


class AdapterUnfinishedError(AdapterBlockedError):
    """Parser or join was not completed. Not a valid stopping state for a specified adapter."""

    def __init__(self, adapter: str, reason: str) -> None:
        super().__init__(adapter, reason, status="UNFINISHED")


class UnexpectedPayloadError(DealEngineError):
    """Raw response did not match the declared Pydantic shape. Never coerce."""


class GeoResolutionError(DealEngineError):
    """Census Geocoder did not return a usable match."""


class AddressMismatchError(DealEngineError):
    """Deal address does not match the market snapshot it was underwritten against."""

    def __init__(self, deal_address: str, snapshot_address: str) -> None:
        super().__init__(
            f"deal address {deal_address!r} does not match snapshot subject_address {snapshot_address!r}"
        )
        self.deal_address = deal_address
        self.snapshot_address = snapshot_address


class RingDataMissingError(DealEngineError):
    """Report cannot render: no ring observations tagged with the subject address."""

    def __init__(self, subject_address: str) -> None:
        super().__init__(
            f"no ring observations tagged with subject_address {subject_address!r}; "
            "refusing to render a report from county/tract or another parcel's rings"
        )
        self.subject_address = subject_address
