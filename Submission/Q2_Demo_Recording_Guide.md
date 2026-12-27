# Q2 Demo Video Recording Guide

> **Note:** No video has been recorded yet. Record **one single continuous walkthrough video** covering all 3 mandatory checkpoints.

- **Recommended Filename:** `Q2_API_Security_Demo.mp4`
- **Upload To:** Google Drive folder `Q2_API_Security` (sharing: **Anyone with the link – Viewer**)

## Checkpoint 1 – Output Window (~45–60s)
1. Run:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest Q2_API_Security\tests\test_q2_replay_security.py -v
   ```
2. Show all passing tests (positive POST→PUT chain, 409 replay rejection within 150ms, concurrent race test, invalid MAC, altered body, expired timestamp, missing token, invalid ID, secret-leak check).
3. Open `Q2_API_Security\reports\q2_replay_report.json` and `Q2_API_Security\reports\q2_security_audit.log`.

## Checkpoint 2 – Source Code (~60s)
1. Open VS Code / Antigravity showing `Q2_API_Security/`.
2. Scroll through:
   - `server/server.js` (raw body capture, HMAC-SHA512, `timingSafeEqual`, atomic nonce/MAC replay guard)
   - `config/q2_protocol.json` (canonical input & expected status codes)
   - `tests/test_q2_replay_security.py` (dynamic header chaining, replay attack within 150ms, high-risk alert evaluator, negative & concurrency tests)

## Checkpoint 3 – GenAI Usage & Prompt History (~30–45s)
1. Show your actual Antigravity/AI chat window used during Q2 development and debugging.
