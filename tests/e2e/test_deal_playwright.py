"""Playwright: load Peppermill, change ask, assert INDICATIVE_ONLY and provenance remain."""

from __future__ import annotations

import asyncio
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator

import pytest
import uvicorn

from deal_engine.api.app import app
from deal_engine.api.store import reset_store


@pytest.fixture
def live_server() -> Iterator[str]:
    reset_store()
    config = uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            urllib.request.urlopen("http://127.0.0.1:8765/v1/deals", timeout=0.5)
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            time.sleep(0.1)
    else:
        server.should_exit = True
        pytest.fail("uvicorn did not start")
    yield "http://127.0.0.1:8765"
    server.should_exit = True
    thread.join(timeout=2)


def test_playwright_deal_page_updates_price_and_keeps_confidence_prefix(live_server: str) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    reset_store()
    # Playwright driver spawn needs Proactor on Windows; db.engine selects Selector for psycopg.
    previous_policy = asyncio.get_event_loop_policy()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(f"{live_server}/deals/peppermill", wait_until="networkidle")
            assert "2877 S Beglis Pkwy" in page.inner_text("[data-testid='subject-address']")
            rec = page.inner_text("[data-testid='confidence']")
            assert rec.startswith("WATCH")
            assert "verified" in rec.lower()
            chips = page.locator(".chip").all_inner_texts()
            assert chips
            assert all(
                text in {"ASSUMED", "ASSERTED_UNVERIFIED", "ESTIMATED", "VERIFIED", "SUBJECTIVE"}
                for text in chips
            )
            numbered = page.locator(".num")
            assert numbered.count() > 0
            for i in range(numbered.count()):
                title = numbered.nth(i).get_attribute("title")
                assert title
            page.fill("[data-testid='purchase-price']", "4500000")
            page.click("[data-testid='apply-price']")
            page.wait_for_selector("text=37500")
            assert "INDICATIVE_ONLY" in page.content()
            assert page.inner_text("[data-testid='confidence']").startswith("WATCH")
            browser.close()
    finally:
        asyncio.set_event_loop_policy(previous_policy)
