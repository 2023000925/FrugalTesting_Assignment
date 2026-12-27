# Q1 Demo Video Recording Guide

> **Note:** No video has been recorded yet. Use OBS Studio, Windows Game Bar (`Win + G`), or Clipchamp to record **one single continuous walkthrough video** showing all 3 mandatory checkpoints.

- **Recommended Filename:** `Q1_Canvas_Automation_Demo.mp4`
- **Upload To:** Google Drive folder `Q1_Canvas_Automation` (sharing: **Anyone with the link – Viewer**)

## Checkpoint 1 – Output Window (~45–60s)
1. Open PowerShell in `C:\Users\HP\.gemini\antigravity\scratch\FrugalTesting_Assignment`.
2. Run:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest Q1_Canvas_Automation\tests\test_q1_canvas.py -v
   ```
3. Show all passing tests clearly on screen.
4. Open `Q1_Canvas_Automation\reports\q1_execution_report.json` and `Q1_Canvas_Automation\screenshots\q1_after_interaction.png` and `q1_error_boundary_scientific.png`.
5. Briefly explain: Fibonacci jitter applied, `rAF` pixel transition detected, `Hover → Drag 15px X → Click` completed, stale frame rejected, and malformed `"1e+7"` triggered the error boundary.

## Checkpoint 2 – Source Code (~60s)
1. Open VS Code / Antigravity showing `Q1_Canvas_Automation/`.
2. Expand and scroll through:
   - `app/ws_server.py` (WebSocket state stream & drift)
   - `app/index.html` (Canvas rendering + error boundary validator)
   - `automation/fibonacci_jitter.py` (1000ms × Fib(step), capped at 8000ms)
   - `automation/circuit_breaker.py` (offset recovery & OPEN/HALF_OPEN states)
   - `automation/canvas_controller.py` (`route_web_socket`, CDP telemetry, `rAF` scanner, chained action)
   - `tests/test_q1_canvas.py`

## Checkpoint 3 – GenAI Usage & Prompt History (~30–45s)
1. Switch to your actual Antigravity/AI chat window used to build and debug Q1.
2. Scroll through your real prompts, error-debugging turns, and refinements.
3. **Never fabricate or stage fake AI chat history.**
