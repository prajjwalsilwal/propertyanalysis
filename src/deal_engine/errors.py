from __future__ import annotations


class DealEngineError(Exception):
    """Base error for the engine. Never swallowed."""


class AdapterBlockedError(DealEngineError):
    """Source is unavailable or not authorized. Do not fabricate data."""

    def __init__(self, adapter: str, reason: str, *, status: str = "BLOCKED") -> None:
        super().__init__(f"{adapter}: {reason}")
        self.adapter = adapter
        self.reason = reason
        self.status = status


class CredentialRequiredError(AdapterBlockedError):
    def __init__(self, adapter: str, env_var: str, signup_url: str) -> None:
        super().__init__(
            adapter,
            f"missing {env_var}; signup: {signup_url}",
            status="BLOCKED_NEEDS_CREDENTIAL",
        )
        self.env_var = env_var
        self.signup_url = signup_url


class UnexpectedPayloadError(DealEngineError):
    """Raw response did not match the declared Pydantic shape. Never coerce."""


class GeoResolutionError(DealEngineError):
    """Census Geocoder did not return a usable match."""
