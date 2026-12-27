"""
Q1 Pytest Suite: Dynamic HTML5 Canvas State Drift & Asynchronous Race Interceptions.
Tests:
  1. Fibonacci jitter model (1000ms * Fib(n), capped at 8000ms)
  2. Circuit breaker state transitions (CLOSED -> OPEN -> HALF_OPEN -> CLOSED)
  3. Live async Playwright E2E with WebSocket interception, Fibonacci jitter, stale-frame
     rejection, rAF pixel-color sync, Hover->Drag 15px->Click, and latency recording
  4. Mismatched server boundary checking: fractional balance triggers error boundary
  5. Mismatched server boundary checking: scientific notation ("1e+7") triggers error boundary
"""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from automation.canvas_controller import CanvasAutomationRunner
from automation.circuit_breaker import CanvasCircuitBreaker, CircuitBreakerOpenError
from automation.fibonacci_jitter import FibonacciJitterModel

REPORTS_DIR = ROOT / "reports"
SCREENSHOTS_DIR = ROOT / "screenshots"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

HTTP_PORT = 18081
WS_PORT = 18082
APP_URL = f"http://127.0.0.1:{HTTP_PORT}/index.html?wsPort={WS_PORT}"


@pytest.fixture(scope="module")
def q1_server():
    env = os.environ.copy()
    env["Q1_HOST"] = "127.0.0.1"
    env["Q1_HTTP_PORT"] = str(HTTP_PORT)
    env["Q1_WS_PORT"] = str(WS_PORT)
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "app" / "ws_server.py")],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    deadline = time.time() + 8.0
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", HTTP_PORT), timeout=0.3):
                with socket.create_connection(("127.0.0.1", WS_PORT), timeout=0.3):
                    break
        except OSError:
            time.sleep(0.1)
    else:
        proc.kill()
        raise RuntimeError("Q1 server failed to start within 8 seconds")

    yield proc
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_fibonacci_jitter_sequence_and_cap():
    model = FibonacciJitterModel(base_delay_ms=1000, max_delay_ms=8000)
    delays = [model.next_delay_ms() for _ in range(8)]
    assert delays == [1000, 1000, 2000, 3000, 5000, 8000, 8000, 8000]


def test_circuit_breaker_open_half_open_recovery():
    cb = CanvasCircuitBreaker(failure_threshold=2, recovery_timeout_ms=50)

    def failing_action(_offset):
        raise RuntimeError("stale canvas frame")

    with pytest.raises(RuntimeError):
        cb.execute_with_offset_recovery(failing_action, lambda: (10, 20), max_retries=2)
    assert cb.state == "OPEN"
    assert cb.offset_recalculations >= 1

    with pytest.raises(CircuitBreakerOpenError):
        cb.execute_with_offset_recovery(failing_action, lambda: (10, 20), max_retries=0)

    time.sleep(0.08)
    result = cb.execute_with_offset_recovery(lambda off: {"ok": True, "offset": off}, lambda: (25, 35), max_retries=0)
    assert result == {"ok": True, "offset": (25, 35)}
    assert cb.state == "CLOSED"


def test_e2e_canvas_raf_jitter_stale_and_chained_interaction(q1_server):
    async def _run():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(viewport={"width": 1024, "height": 800})
            page = await context.new_page()

            runner = CanvasAutomationRunner(page)
            await runner.attach_cdp_telemetry()
            await runner.install_ws_interceptor(
                ws_port=WS_PORT,
                inject_jitter_steps=2,
                inject_stale_once=True,
            )

            await page.goto(APP_URL, wait_until="domcontentloaded")
            # Capture initial gray loading state before active tile arrives
            await page.screenshot(path=str(SCREENSHOTS_DIR / "q1_before_interaction.png"))

            report = await runner.execute_guarded_flow(
                screenshot_after=SCREENSHOTS_DIR / "q1_after_interaction.png",
            )
            await browser.close()
            return report

    report = asyncio.run(_run())

    with open(REPORTS_DIR / "q1_execution_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    assert report["transition"]["sawGrayLoading"] is True
    assert report["transition"]["activePixelSamples"] >= 80
    assert report["jitter_history"][0]["delay_ms"] == 1000
    assert report["jitter_history"][1]["delay_ms"] == 1000
    assert report["interaction"]["drag_dx"] == 15
    assert report["canvas_meta"]["interactionCount"] >= 1
    assert report["canvas_meta"]["selectedTileId"] is not None
    assert report["canvas_meta"]["dragDistanceX"] == 15
    assert report["cdp_frames_observed"] >= 2
    assert any(e["event"] == "STALE_FRAME_INJECTED" for e in report["intercepted_events"])
    assert report["canvas_meta"]["staleFramesRejected"] >= 1
    assert report["canvas_meta"]["errorCount"] == 0


@pytest.mark.parametrize(
    "bad_value,label",
    [
        (1234.5678, "fractional"),
        ("1e+7", "scientific"),
    ],
)
def test_malformed_server_state_triggers_error_boundary(q1_server, bad_value, label):
    async def _run():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(viewport={"width": 1024, "height": 800})
            page = await context.new_page()

            runner = CanvasAutomationRunner(page)
            await runner.install_ws_interceptor(
                ws_port=WS_PORT,
                inject_jitter_steps=0,
                inject_corrupt_payload=bad_value,
            )
            await page.goto(APP_URL, wait_until="domcontentloaded")

            alert = page.locator('[data-testid="error-boundary-alert"]')
            await alert.wait_for(state="visible", timeout=8000)
            alert_text = await alert.inner_text()
            errors = await page.evaluate("() => window.__CANVAS_ERROR_BOUNDARY__")
            await page.screenshot(path=str(SCREENSHOTS_DIR / f"q1_error_boundary_{label}.png"))
            await browser.close()
            return alert_text, errors

    alert_text, errors = asyncio.run(_run())

    assert len(errors) >= 1
    assert "STATE_VALIDATION_ERROR" in alert_text
    assert errors[0]["code"] == "STATE_VALIDATION_ERROR"
    if label == "fractional":
        assert "Fractional" in errors[0]["message"]
    else:
        assert "Scientific notation" in errors[0]["message"]
