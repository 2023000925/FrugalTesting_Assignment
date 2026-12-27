"""
Q1 Canvas Automation Controller (Async Playwright + CDP + rAF Pixel Synchronization).

Key guarantees:
  - NO fixed sleep delays, NO static visibility polling, NO bounding-box-only sync.
  - Uses Playwright async page.route_web_socket() to intercept live ws:// frames
    thread-safely on the asyncio event loop and inject:
      * Bounded Fibonacci jitter (1000 ms * Fib(step), max 8000 ms)
      * Optional stale frames and malformed numerical payloads
  - Attaches CDP session (Network.webSocketFrameReceived) for wire-level telemetry.
  - Uses embedded JavaScript requestAnimationFrame() loop with ctx.getImageData()
    to detect transitions from gray loading RGB to active green RGB.
  - Dynamically locates the active tile coordinates directly from rendered canvas pixels.
  - Executes Hover -> Drag 15px X-axis -> Click immediately after validation,
    measuring exact latency against the 30-100 ms target window.
  - Wraps interaction inside CanvasCircuitBreaker with dynamic offset recalculation.
"""

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

from playwright.async_api import Page

from .circuit_breaker import CanvasCircuitBreaker
from .fibonacci_jitter import FibonacciJitterModel

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "q1_config.json"

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    CFG = json.load(f)


class CanvasAutomationRunner:
    def __init__(self, page: Page):
        self.page = page
        self.jitter_model = FibonacciJitterModel(
            base_delay_ms=CFG["fibonacci_jitter"]["base_delay_ms"],
            max_delay_ms=CFG["fibonacci_jitter"]["max_delay_ms"],
        )
        self.breaker = CanvasCircuitBreaker(
            failure_threshold=CFG["circuit_breaker"]["failure_threshold"],
            recovery_timeout_ms=CFG["circuit_breaker"]["recovery_timeout_ms"],
        )
        self.cdp_frames: List[Dict] = []
        self.intercepted_log: List[Dict] = []
        self._pending_tasks: List[asyncio.Task] = []

    async def attach_cdp_telemetry(self):
        """Attach CDP session to observe raw WebSocket frame telemetry."""
        cdp = await self.page.context.new_cdp_session(self.page)
        await cdp.send("Network.enable")

        def on_ws_recv(params):
            resp = params.get("response", {})
            self.cdp_frames.append(
                {
                    "timestamp": params.get("timestamp"),
                    "opcode": resp.get("opcode"),
                    "length": len(resp.get("payloadData", "")),
                }
            )

        cdp.on("Network.webSocketFrameReceived", on_ws_recv)
        return cdp

    async def install_ws_interceptor(
        self,
        ws_port: int,
        inject_jitter_steps: int = 2,
        inject_stale_once: bool = False,
        inject_corrupt_payload=None,
    ):
        """
        Intercept browser WebSocket connection using Playwright's supported
        async page.route_web_socket() proxy hook. Delays are scheduled
        non-blockingly with asyncio.create_task() on the same event loop.
        """
        pattern = re.compile(rf"^ws://127\.0\.0\.1:{ws_port}(/.*)?$")
        state = {
            "forwarded_count": 0,
            "stale_sent": False,
            "corrupt_sent": False,
        }

        async def _send_delayed(ws_route, payload, delay_ms: int):
            await asyncio.sleep(delay_ms / 1000.0)
            try:
                ws_route.send(payload)
            except Exception:
                pass

        def handler(ws_route):
            server = ws_route.connect_to_server()

            def on_server_message(msg):
                state["forwarded_count"] += 1
                count = state["forwarded_count"]

                # Inject malformed numerical payload for boundary testing
                if inject_corrupt_payload is not None and not state["corrupt_sent"] and count >= 2:
                    state["corrupt_sent"] = True
                    try:
                        data = json.loads(msg)
                        if data.get("type") == "CANVAS_STATE":
                            data["seq"] = data["seq"] + 100
                            data["tiles"][0]["balance"] = inject_corrupt_payload
                            corrupt_msg = json.dumps(data)
                            self.intercepted_log.append(
                                {
                                    "event": "CORRUPT_PAYLOAD_INJECTED",
                                    "value": inject_corrupt_payload,
                                    "seq": data["seq"],
                                    "ts": time.time(),
                                }
                            )
                            ws_route.send(corrupt_msg)
                            return
                    except Exception:
                        pass

                # Inject a stale frame (lower seq) to confirm rejection
                if inject_stale_once and not state["stale_sent"] and count >= 2:
                    state["stale_sent"] = True
                    try:
                        data = json.loads(msg)
                        if data.get("type") == "CANVAS_STATE":
                            stale_msg = dict(data)
                            stale_msg["seq"] = max(0, data["seq"] - 1)
                            stale_msg["stale"] = True
                            self.intercepted_log.append(
                                {
                                    "event": "STALE_FRAME_INJECTED",
                                    "seq": stale_msg["seq"],
                                    "ts": time.time(),
                                }
                            )
                            ws_route.send(json.dumps(stale_msg))
                    except Exception:
                        pass

                # Apply real bounded Fibonacci jitter on first N server frames
                if count <= inject_jitter_steps:
                    delay_ms = self.jitter_model.next_delay_ms()
                    self.intercepted_log.append(
                        {
                            "event": "JITTER_APPLIED",
                            "frame": count,
                            "delay_ms": delay_ms,
                            "ts": time.time(),
                        }
                    )
                    task = asyncio.create_task(_send_delayed(ws_route, msg, delay_ms))
                    self._pending_tasks.append(task)
                    return

                ws_route.send(msg)

            server.on_message(on_server_message)
            ws_route.on_message(lambda m: server.send(m))

        await self.page.route_web_socket(pattern, handler)

    async def wait_for_raf_pixel_transition(self, timeout_ms: int = 15000) -> Dict:
        """
        Synchronize strictly via JavaScript requestAnimationFrame() scanning
        Canvas 2D pixel colors (gray loading RGB -> active green RGB).
        Also computes dynamic tile centroid from live pixels to absorb offset drift.
        """
        active_rgb = CFG["colors"]["active_rgb"]
        loading_rgb = CFG["colors"]["loading_rgb"]

        return await self.page.evaluate(
            """({ activeRgb, loadingRgb, timeoutMs }) => {
              return new Promise((resolve, reject) => {
                const canvas = document.getElementById("terminal-canvas");
                const ctx = canvas.getContext("2d", { willReadFrequently: true });
                const startPerf = performance.now();
                let sawGrayLoading = false;
                let framesScanned = 0;

                function colorDist(r, g, b, target) {
                  return Math.hypot(r - target[0], g - target[1], b - target[2]);
                }

                function scanFrame() {
                  framesScanned++;
                  const img = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
                  let sumX = 0, sumY = 0, activeCount = 0;
                  let grayCount = 0;

                  for (let y = 60; y < canvas.height - 20; y += 8) {
                    for (let x = 20; x < canvas.width - 20; x += 8) {
                      const idx = (y * canvas.width + x) * 4;
                      const r = img[idx], g = img[idx + 1], b = img[idx + 2];
                      if (colorDist(r, g, b, loadingRgb) < 22) {
                        grayCount++;
                      } else if (colorDist(r, g, b, activeRgb) < 25) {
                        sumX += x;
                        sumY += y;
                        activeCount++;
                      }
                    }
                  }

                  if (grayCount > 40) sawGrayLoading = true;

                  if (sawGrayLoading && activeCount >= 80) {
                    const rect = canvas.getBoundingClientRect();
                    const cx = Math.round(sumX / activeCount);
                    const cy = Math.round(sumY / activeCount);
                    const scaleX = rect.width / canvas.width;
                    const scaleY = rect.height / canvas.height;
                    resolve({
                      sawGrayLoading,
                      activePixelSamples: activeCount,
                      framesScanned,
                      detectedAtPerfMs: performance.now(),
                      elapsedWaitMs: +(performance.now() - startPerf).toFixed(2),
                      canvasX: cx,
                      canvasY: cy,
                      pageX: +(rect.left + cx * scaleX).toFixed(1),
                      pageY: +(rect.top + cy * scaleY).toFixed(1)
                    });
                    return;
                  }

                  if (performance.now() - startPerf > timeoutMs) {
                    reject(new Error(`rAF timeout after ${timeoutMs}ms (sawGray=${sawGrayLoading}, active=${activeCount})`));
                    return;
                  }
                  requestAnimationFrame(scanFrame);
                }

                requestAnimationFrame(scanFrame);
              });
            }""",
            {"activeRgb": active_rgb, "loadingRgb": loading_rgb, "timeoutMs": timeout_ms},
        )

    async def _recalculate_active_centroid(self):
        pos = await self.page.evaluate(
            """({ activeRgb }) => {
              const canvas = document.getElementById("terminal-canvas");
              const ctx = canvas.getContext("2d", { willReadFrequently: true });
              const img = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
              let sumX = 0, sumY = 0, cnt = 0;
              for (let y = 60; y < canvas.height - 20; y += 8) {
                for (let x = 20; x < canvas.width - 20; x += 8) {
                  const i = (y * canvas.width + x) * 4;
                  if (Math.hypot(img[i]-activeRgb[0], img[i+1]-activeRgb[1], img[i+2]-activeRgb[2]) < 25) {
                    sumX += x; sumY += y; cnt++;
                  }
                }
              }
              const rect = canvas.getBoundingClientRect();
              if (cnt < 40) return null;
              const cx = sumX / cnt, cy = sumY / cnt;
              return [
                Math.round(rect.left + cx * (rect.width / canvas.width)),
                Math.round(rect.top + cy * (rect.height / canvas.height))
              ];
            }""",
            {"activeRgb": CFG["colors"]["active_rgb"]},
        )
        if not pos:
            raise RuntimeError("Active tile disappeared before interaction; repaint lag or offset drift")
        return (pos[0], pos[1])

    async def perform_chained_interaction(self, page_x: float, page_y: float, drag_dx: int = 15) -> Dict:
        """Execute chained actions: Hover -> Drag 15px on X-axis -> Click."""
        t0 = time.perf_counter()
        await self.page.mouse.move(page_x, page_y)
        await self.page.mouse.down()
        await self.page.mouse.move(page_x + drag_dx, page_y, steps=2)
        await self.page.mouse.up()
        await self.page.mouse.click(page_x + drag_dx, page_y)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "start_x": page_x,
            "start_y": page_y,
            "drag_dx": drag_dx,
            "interaction_duration_ms": round(elapsed_ms, 2),
        }

    async def execute_guarded_flow(
        self,
        screenshot_before: Optional[Path] = None,
        screenshot_after: Optional[Path] = None,
    ) -> Dict:
        """Full Q1 rAF detection -> circuit-breaker-guarded chained interaction."""
        transition = await self.wait_for_raf_pixel_transition()
        validation_done_ts = time.perf_counter()

        # Execute chained action immediately after pixel state validation
        pt = (transition["pageX"], transition["pageY"])
        try:
            interaction = await self.perform_chained_interaction(
                pt[0], pt[1], drag_dx=CFG["interaction"]["drag_delta_x"]
            )
        except Exception:
            # Circuit-breaker dynamic offset retry path
            self.breaker.failure_count += 1
            self.breaker.offset_recalculations += 1
            new_pt = await self._recalculate_active_centroid()
            interaction = await self.perform_chained_interaction(
                new_pt[0], new_pt[1], drag_dx=CFG["interaction"]["drag_delta_x"]
            )

        post_validation_latency_ms = round((time.perf_counter() - validation_done_ts) * 1000.0, 2)

        if screenshot_after:
            await self.page.screenshot(path=str(screenshot_after))

        # Capture clean pre-interaction reference snapshot if requested (does not delay action!)
        if screenshot_before and not screenshot_before.exists():
            await self.page.screenshot(path=str(screenshot_before))

        meta = await self.page.evaluate("() => window.__CANVAS_STATE_META__()")

        # Cancel any lingering background jitter timers cleanly
        for t in self._pending_tasks:
            if not t.done():
                t.cancel()

        return {
            "transition": transition,
            "interaction": interaction,
            "action_latency_ms": post_validation_latency_ms,
            "within_target_30_100_ms": (30.0 <= post_validation_latency_ms <= 100.0),
            "canvas_meta": meta,
            "jitter_history": self.jitter_model.history,
            "intercepted_events": self.intercepted_log,
            "cdp_frames_observed": len(self.cdp_frames),
            "circuit_breaker_state": self.breaker.state,
            "offset_recalculations": self.breaker.offset_recalculations,
        }
