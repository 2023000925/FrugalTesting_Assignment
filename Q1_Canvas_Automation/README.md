# Q1 – Dynamic HTML5 Canvas State Drifts & Asynchronous Race Interceptions

## Overview
An isolated local testbed demonstrating **non-DOM, pixel-synchronized automation** against a live WebSocket-streaming HTML5 `<canvas>` dashboard. No HTML buttons are used for canvas targets.

## Architecture
- `app/ws_server.py` — Local HTTP static server (`127.0.0.1:8081`) + WebSocket broadcaster (`127.0.0.1:8082`) emitting deterministic loading/active tile frames with dynamic grid offset drift.
- `app/index.html` — Interactive `<canvas>` terminal with a **structured client-side error boundary** that rejects fractional balances, scientific notation (`1e+7`), non-numeric strings, and stale frames.
- `automation/fibonacci_jitter.py` — Bounded jitter scheduler: `Delay = min(1000 ms × Fibonacci(step), 8000 ms)`.
- `automation/circuit_breaker.py` — `CLOSED → OPEN → HALF_OPEN` circuit breaker with dynamic pixel-offset recalculation on drift or repaint lag.
- `automation/canvas_controller.py` — Playwright `page.route_web_socket()` interceptor, CDP `Network.webSocketFrameReceived` telemetry, embedded JS `requestAnimationFrame()` pixel-color scanner, and chained action (`Hover → Drag 15px X → Click`).
- `tests/test_q1_canvas.py` — Full unit + E2E Playwright test suite.

## Run Locally (Windows PowerShell)
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\FrugalTesting_Assignment
.\.venv\Scripts\python.exe -m pytest Q1_Canvas_Automation\tests\test_q1_canvas.py -v --html=Q1_Canvas_Automation\reports\pytest_report.html --self-contained-html
```

To inspect the live Canvas app manually:
```powershell
.\.venv\Scripts\python.exe Q1_Canvas_Automation\app\ws_server.py
# Open http://127.0.0.1:8081/index.html in your browser
```

## Browser-Level Interception Limitations (Honest Note)
- Chromium's **CDP `Network.webSocketFrameReceived`** is read-only for frame observation; it cannot directly stall or rewrite incoming packets by itself.
- **Playwright `page.route_web_socket()`** actively intercepts, delays, and mutates WebSocket messages inside the browser run. However, in real production websites using anti-bot protections, binary protobuf wrappers, or certificate pinning, deep modification is restricted—which is why this solution runs on an isolated local testbed.
- The **30–100 ms chained interaction target window** depends on OS scheduling and headless browser IPC speed; actual measured elapsed latency is saved transparently inside `reports/q1_execution_report.json` rather than masked.
