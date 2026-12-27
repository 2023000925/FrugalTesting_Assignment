"""
Q1 - Dynamic HTML5 Canvas Streaming Testbed Server
Serves:
  - HTTP static files (index.html) on Q1_HTTP_PORT (default 8081)
  - WebSocket live state broadcaster on Q1_WS_PORT (default 8082)

Uses only local loopback (127.0.0.1). Designed for deterministic testing of:
  - Gray (loading) -> Green (active) canvas pixel transitions
  - Dynamic grid offset drift across ticks
  - Controlled stale frames and malformed numerical payloads via query/commands
"""

import asyncio
import functools
import http.server
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Set

import websockets

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
CONFIG_PATH = ROOT / "config" / "q1_config.json"

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    CFG = json.load(f)

HOST = os.getenv("Q1_HOST", CFG["host"])
HTTP_PORT = int(os.getenv("Q1_HTTP_PORT", str(CFG["http_port"])))
WS_PORT = int(os.getenv("Q1_WS_PORT", str(CFG["ws_port"])))


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        # Keep stdout clean while preserving server errors
        pass


def start_http_server(host: str, port: int, directory: Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer((host, port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def build_frame(
    seq: int,
    active_tile_index: int = 1,
    offset_x: int = 0,
    offset_y: int = 0,
    balance_override=None,
    stale: bool = False,
) -> dict:
    cols = CFG["grid_cols"]
    rows = CFG["grid_rows"]
    tiles = []
    symbols = ["FRGL", "BNXT", "NODE", "PYTH", "PLAY", "SECU"]
    base_prices = [1425, 2810, 940, 1650, 3120, 780]

    for idx in range(cols * rows):
        is_active = idx == active_tile_index
        value = balance_override if (is_active and balance_override is not None) else base_prices[idx] + seq
        tiles.append(
            {
                "id": f"TILE-{idx}",
                "symbol": symbols[idx],
                "state": "ACTIVE" if is_active else "LOADING",
                "balance": value,
                "row": idx // cols,
                "col": idx % cols,
            }
        )

    return {
        "type": "CANVAS_STATE",
        "seq": seq,
        "timestamp_ms": int(time.time() * 1000),
        "offset_x": offset_x,
        "offset_y": offset_y,
        "stale": stale,
        "active_tile_index": active_tile_index,
        "tiles": tiles,
    }


class CanvasStreamHub:
    def __init__(self):
        self.clients: Set = set()
        self.seq = 0
        self.mode = "normal"
        self.interactions = []
        self.error_reports = []
        self.stop_event = asyncio.Event()

    async def broadcast(self, message: dict):
        if not self.clients:
            return
        raw = json.dumps(message)
        stale_clients = []
        for ws in list(self.clients):
            try:
                await ws.send(raw)
            except Exception:
                stale_clients.append(ws)
        for ws in stale_clients:
            self.clients.discard(ws)

    async def handle_client(self, ws):
        self.clients.add(ws)
        try:
            # Immediate initial loading frame (seq=1) so browser renders gray baseline right away
            init_frame = build_frame(seq=1, active_tile_index=-1, offset_x=0, offset_y=0)
            await ws.send(json.dumps(init_frame))

            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                mtype = msg.get("type")
                if mtype == "SET_MODE":
                    self.mode = msg.get("mode", "normal")
                    await ws.send(json.dumps({"type": "MODE_ACK", "mode": self.mode}))
                elif mtype == "INTERACTION_EVENT":
                    self.interactions.append(msg)
                    await ws.send(json.dumps({"type": "INTERACTION_ACK", "received": msg}))
                elif mtype == "ERROR_BOUNDARY_REPORT":
                    self.error_reports.append(msg)
                    await ws.send(json.dumps({"type": "ERROR_ACK", "status": "LOGGED"}))
                elif mtype == "REQUEST_FRAME":
                    self.seq = max(self.seq + 1, int(msg.get("seq", self.seq + 1)))
                    frame = build_frame(
                        seq=self.seq,
                        active_tile_index=int(msg.get("active_tile_index", 1)),
                        offset_x=int(msg.get("offset_x", 0)),
                        offset_y=int(msg.get("offset_y", 0)),
                        balance_override=msg.get("balance_override"),
                        stale=bool(msg.get("stale", False)),
                    )
                    await ws.send(json.dumps(frame))
        finally:
            self.clients.discard(ws)

    async def broadcaster_loop(self):
        # Controlled cycle: first loading frames, then active frames with deterministic grid drift
        drift_pattern = [(0, 0), (14, 8), (22, -6), (6, 14), (-10, 4)]
        tick = 1
        while not self.stop_event.is_set():
            await asyncio.sleep(0.55)
            if not self.clients:
                continue
            tick += 1
            self.seq = max(self.seq + 1, tick)
            dx, dy = drift_pattern[(tick // 2) % len(drift_pattern)]

            # Alternate gray loading -> active tile deterministically so rAF sees transitions
            if tick <= 2:
                active_idx = -1
            elif self.mode == "drift_shift":
                active_idx = 2
                dx, dy = 28, 16
            else:
                active_idx = (tick // 2) % 6

            frame = build_frame(seq=self.seq, active_tile_index=active_idx, offset_x=dx, offset_y=dy)
            await self.broadcast(frame)


async def run_server(host: str = HOST, http_port: int = HTTP_PORT, ws_port: int = WS_PORT):
    http_server_obj = start_http_server(host, http_port, APP_DIR)
    hub = CanvasStreamHub()
    print(f"[Q1] HTTP Server listening at http://{host}:{http_port}", flush=True)
    print(f"[Q1] WebSocket Server listening at ws://{host}:{ws_port}", flush=True)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, hub.stop_event.set)
        except NotImplementedError:
            pass

    async with websockets.serve(hub.handle_client, host, ws_port):
        broadcaster = asyncio.create_task(hub.broadcaster_loop())
        try:
            await hub.stop_event.wait()
        finally:
            broadcaster.cancel()
            http_server_obj.shutdown()
            http_server_obj.server_close()


if __name__ == "__main__":
    try:
        asyncio.run(run_server())
    except KeyboardInterrupt:
        print("\n[Q1] Server stopped cleanly.")
        sys.exit(0)
