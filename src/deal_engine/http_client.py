"""Shared HTTP helper: exponential backoff on 429/5xx, max 4 attempts, honor Retry-After."""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
import structlog

from deal_engine.constants import (
    BACKOFF_MULTIPLIER,
    HTTP_TIMEOUT_SECONDS,
    INITIAL_BACKOFF_SECONDS,
    MAX_RETRY_ATTEMPTS,
)
from deal_engine.types import SmokeResult

log = structlog.get_logger(__name__)

RETRY_STATUS: frozenset[int] = frozenset({429, 500, 502, 503, 504})


def http_smoke(url: str, status_code: int, *, ok_detail: str) -> SmokeResult:
    if status_code == 200:
        return SmokeResult(ok=True, status="SUCCESS", detail=ok_detail, http_status=200)
    return SmokeResult(
        ok=False,
        status="BLOCKED_EXTERNAL",
        detail=f"HTTP {status_code} {url}",
        http_status=status_code,
    )


def build_client(*, timeout: float = HTTP_TIMEOUT_SECONDS) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout),
        follow_redirects=True,
        # HUD's LIHTC CDN returns an empty 202 to a non-browser UA.
        headers={"User-Agent": "Mozilla/5.0 (compatible; deal-engine/0.1; public-data research)"},
    )


async def probe_url(client: httpx.AsyncClient, url: str) -> tuple[int, bool]:
    """Confirm a URL returns 200 without downloading the rest of a large body."""
    delay = INITIAL_BACKOFF_SECONDS
    last_error: Exception | None = None
    for attempt in range(MAX_RETRY_ATTEMPTS):
        try:
            async with client.stream("GET", url) as response:
                if response.status_code in RETRY_STATUS and attempt < MAX_RETRY_ATTEMPTS - 1:
                    wait = _retry_after_seconds(response, delay)
                    await response.aclose()
                    await asyncio.sleep(wait)
                    delay *= BACKOFF_MULTIPLIER
                    continue
                got_body = False
                async for chunk in response.aiter_bytes():
                    got_body = bool(chunk)
                    break
                return response.status_code, got_body
        except httpx.TransportError as exc:
            last_error = exc
            if attempt >= MAX_RETRY_ATTEMPTS - 1:
                raise
            await asyncio.sleep(delay)
            delay *= BACKOFF_MULTIPLIER
    if last_error is not None:
        raise last_error
    msg = "probe_url exhausted without a response"
    raise RuntimeError(msg)


def _retry_after_seconds(response: httpx.Response, fallback: float) -> float:
    raw = response.headers.get("Retry-After")
    if raw is None:
        return fallback
    try:
        return max(float(raw), 0.0)
    except ValueError:
        return fallback


async def request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    attempts: int = MAX_RETRY_ATTEMPTS,
    **kwargs: Any,
) -> httpx.Response:
    delay = INITIAL_BACKOFF_SECONDS
    last_response: httpx.Response | None = None
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            response = await client.request(method, url, **kwargs)
        except httpx.TransportError as exc:
            last_error = exc
            if attempt >= attempts - 1:
                raise
            log.warning("http_transport_retry", url=url, attempt=attempt + 1, error=str(exc))
            await asyncio.sleep(delay)
            delay *= BACKOFF_MULTIPLIER
            continue
        if response.status_code in RETRY_STATUS:
            last_response = response
            if attempt >= attempts - 1:
                return response
            wait = _retry_after_seconds(response, delay)
            log.warning(
                "http_status_retry",
                url=url,
                status=response.status_code,
                attempt=attempt + 1,
                wait=wait,
            )
            await asyncio.sleep(wait)
            delay *= BACKOFF_MULTIPLIER
            continue
        return response
    if last_response is not None:
        return last_response
    if last_error is not None:
        raise last_error
    msg = "request_with_retry exhausted without a response"
    raise RuntimeError(msg)


def redact_secrets(url: str) -> str:
    """Strip API keys from URLs before they are stored as provenance."""
    parts = urlsplit(url)
    query = [
        (key, "REDACTED" if key.lower() in {"key", "token", "apikey", "api_key"} else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

