# Q2 – Cryptographic Replay Testing, Stateful Nonces & Hash-Chain API Chaining

## Overview
A local Node.js + Express API security sandbox paired with a Python `requests` + `pytest` suite that tests **HMAC-SHA512 request signing**, **stateful challenge nonces**, **timestamp freshness**, and **atomic replay protection**.

## Protocol (`config/q2_protocol.json`)
1. `POST /api/transactions`
   - Returns `201 Created` with dynamic response headers:
     - `X-Transaction-Id`
     - `X-Challenge-Token`
     - `X-Salt-Sequence`
     - `X-Server-Timestamp-Us`
2. `PUT /api/transactions/:id`
   - Requires headers: `X-Frugal-Mac`, `X-Challenge-Token`, `X-Request-Timestamp-Us`, `X-Salt-Sequence`
   - Canonical HMAC-SHA512 input:
     `<raw_request_body>|<request_timestamp_us>|<salt_sequence>|<challenge_token>`
   - Verified with **`crypto.timingSafeEqual()`** (constant-time comparison).
   - Consumed nonces & MACs are committed synchronously in a single Node event-loop turn (atomic check-and-set) so **concurrent duplicate requests cannot both succeed**.
   - Replay response: **`HTTP 409 Conflict`** (`REPLAY_DETECTED`).

## Security Controls
- Zero hardcoded production secrets (reads `Q2_HMAC_SECRET` from environment or creates an ephemeral CSPRNG secret for isolated runs).
- Audit logs saved to `reports/q2_security_audit.log` **without ever printing secret keys**.
- Test suite includes a vulnerability alert verifier that emits `HIGH_RISK_DATA_MUTATION_VULNERABILITY` if a replay unexpectedly returns `200`/`201`.

## Run Locally (Windows PowerShell)
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\FrugalTesting_Assignment
.\.venv\Scripts\python.exe -m pytest Q2_API_Security\tests\test_q2_replay_security.py -v --html=Q2_API_Security\reports\pytest_report.html --self-contained-html
```
