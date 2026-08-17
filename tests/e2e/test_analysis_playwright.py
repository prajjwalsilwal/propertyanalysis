"""Playwright: one-button analysis page at /."""

from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator

import pytest
import uvicorn

from deal_engine.analysis.store import reset_analyses
from deal_engine.api.app import app
from deal_engine.api.store import reset_store


@pytest.fixture
def live_server() -> Iterator[str]:
    os.environ["DEAL_ENGINE_FAKE_ANALYSIS"] = "1"
    reset_store()
    reset_analyses()
    config = uvicorn.Config(app, host="127.0.0.1", port=8766, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            urllib.request.urlopen("http://127.0.0.1:8766/", timeout=2)
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            time.sleep(0.1)
    else:
        server.should_exit = True
        pytest.fail("uvicorn did not start")
    yield "http://127.0.0.1:8766"
    server.should_exit = True
    os.environ.pop("DEAL_ENGINE_FAKE_ANALYSIS", None)
    thread.join(timeout=2)


def test_playwright_run_analysis_renders_verdict(live_server: str) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    previous_policy = asyncio.get_event_loop_policy()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(f"{live_server}/", wait_until="networkidle")
            page.fill("[data-testid='address']", "2877 S Beglis Pkwy, Sulphur, LA 70665")
            page.fill("[data-testid='units']", "120")
            page.fill("[data-testid='year-built']", "2006")
            page.fill("[data-testid='asking-price']", "5000000")
            page.click("[data-testid='run-analysis']")
            page.wait_for_selector("[data-testid='verdict']", timeout=30000)
            text = page.inner_text("[data-testid='verdict']").lower()
            assert "cannot buy" in text
            body = page.content().lower()
            assert "rent roll" in body
            assert "t-12" in body or "insurance" in body
            page.locator("[data-testid='appendix'] summary").click()
            page.wait_for_selector("[data-testid='snapshot']")
            numbered = page.locator("[data-testid='snapshot'] .num")
            assert numbered.count() > 0
            for i in range(numbered.count()):
                title = numbered.nth(i).get_attribute("title")
                assert title
                classes = numbered.nth(i).get_attribute("class") or ""
                assert "text-red" not in classes
                assert "text-amber" not in classes
            for severity in ("CRITICAL", "HIGH", "MEDIUM", "INFO"):
                loc = page.locator(f"[data-testid='finding-{severity}']")
                assert loc.count() > 0, severity
            critical_class = page.locator("[data-testid='finding-CRITICAL']").first.get_attribute("class") or ""
            high_class = page.locator("[data-testid='finding-HIGH']").first.get_attribute("class") or ""
            medium_class = page.locator("[data-testid='finding-MEDIUM']").first.get_attribute("class") or ""
            info_class = page.locator("[data-testid='finding-INFO']").first.get_attribute("class") or ""
            assert critical_class != high_class
            assert high_class != medium_class
            assert medium_class != info_class
            page.fill("[data-testid='parcel-assessed']", "3000000")
            page.fill("[data-testid='parcel-source-url']", "https://example.test/assessor/parcel-1")
            page.fill("[data-testid='parcel-source-name']", "Calcasieu Parish Assessor")
            page.fill("[data-testid='parcel-retrieved-date']", "2026-08-15")
            page.fill("[data-testid='parcel-entered-by']", "analyst")
            page.click("[data-testid='parcel-save']")
            page.wait_for_selector("[data-testid='price-to-assessed-ratio']", timeout=15000)
            ratio = page.locator("[data-testid='price-to-assessed-ratio']")
            title = ratio.get_attribute("title")
            assert title
            assert "https://example.test/assessor/parcel-1" in title
            page.fill("[data-testid='survey-name']", "Oaks at Beglis")
            page.fill("[data-testid='survey-address']", "100 Nearby Rd, Sulphur, LA 70665")
            page.fill("[data-testid='survey-rent-2br']", "1100")
            page.fill("[data-testid='survey-occupancy']", "0.90")
            page.fill("[data-testid='survey-source-url']", "https://example.test/call-sheet")
            page.fill("[data-testid='survey-source-name']", "Phone survey")
            page.fill("[data-testid='survey-retrieved-date']", "2026-08-16")
            page.fill("[data-testid='survey-entered-by']", "analyst")
            page.click("[data-testid='survey-save']")
            page.wait_for_selector("[data-testid='comp-occupancy-median']", timeout=15000)
            occ = page.locator("[data-testid='comp-occupancy-median']")
            occ_title = occ.get_attribute("title")
            assert occ_title
            assert "https://example.test/call-sheet" in occ_title
            assert page.locator("[data-rule='comp_occupancy_gap']").count() > 0
            for section in (
                "section-overview",
                "section-market",
                "section-rents",
                "section-supply",
                "section-risk",
                "section-capital",
                "section-data-room",
            ):
                assert page.locator(f"[data-testid='{section}']").count() > 0, section
            browser.close()
    finally:
        asyncio.set_event_loop_policy(previous_policy)
