"""
Q2 Automated Cryptographic Replay & API Security Test Suite (Python Requests + Pytest).

Tests:
  1. Dynamic sequence chaining (POST -> extract header ID, challenge, timestamp, salt)
  2. HMAC-SHA512 signed PUT request (X-Frugal-Mac) -> 200 OK
  3. Immediate Replay Attack within 150 ms with identical raw body & headers -> 409 Conflict
  4. High-risk vulnerability alert verification (when a mock vulnerable server returns 200/201)
  5. Concurrent duplicate race condition (2 parallel PUTs -> exactly one 200, one 409)
  6. Negative tests: invalid MAC, altered body, expired timestamp, missing token, invalid tx ID
  7. Audit log verification confirming secrets are NEVER written to logs
"""

import concurrent.futures
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = ROOT / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

TEST_PORT = 13002
BASE_URL = f"http://127.0.0.1:{TEST_PORT}"
TEST_SECRET = secrets.token_hex(32)


def build_hmac_sha512(secret: str, raw_body: bytes, timestamp_us: str, salt: str, challenge: str) -> str:
    mac = hmac.new(secret.encode("utf-8"), digestmod=hashlib.sha512)
    mac.update(raw_body)
    mac.update(b"|")
    mac.update(timestamp_us.encode("utf-8"))
    mac.update(b"|")
    mac.update(salt.encode("utf-8"))
    mac.update(b"|")
    mac.update(challenge.encode("utf-8"))
    return mac.hexdigest()


def evaluate_replay_response(status_code: int, tx_id: str) -> dict:
    """Throws structured high-risk vulnerability alert if backend accepts a replayed mutation."""
    if status_code in (200, 201):
        alert = {
            "severity": "HIGH",
            "alert": "HIGH_RISK_DATA_MUTATION_VULNERABILITY",
            "tx_id": tx_id,
            "status_code": status_code,
            "message": "Server accepted a replayed request with duplicate nonce/MAC!",
        }
        return alert
    return {
        "severity": "NONE",
        "alert": "REPLAY_BLOCKED",
        "tx_id": tx_id,
        "status_code": status_code,
    }


def create_tx():
    resp = requests.post(
        f"{BASE_URL}/api/transactions",
        json={"amount": 500, "currency": "INR", "description": "Initial order"},
        timeout=5,
    )
    assert resp.status_code == 201
    return {
        "tx_id": resp.headers["X-Transaction-Id"],
        "challenge": resp.headers["X-Challenge-Token"],
        "salt": resp.headers["X-Salt-Sequence"],
        "server_ts_us": resp.headers["X-Server-Timestamp-Us"],
        "body": resp.json(),
    }


def sign_put(tx: dict, payload_dict: dict, timestamp_us: str = None, secret: str = TEST_SECRET):
    raw_body = json.dumps(payload_dict, separators=(",", ":")).encode("utf-8")
    ts_us = timestamp_us if timestamp_us is not None else tx["server_ts_us"]
    mac = build_hmac_sha512(secret, raw_body, ts_us, tx["salt"], tx["challenge"])
    headers = {
        "Content-Type": "application/json",
        "X-Frugal-Mac": mac,
        "X-Challenge-Token": tx["challenge"],
        "X-Request-Timestamp-Us": ts_us,
        "X-Salt-Sequence": tx["salt"],
    }
    return raw_body, headers


@pytest.fixture(scope="module")
def q2_server():
    env = os.environ.copy()
    env["Q2_HOST"] = "127.0.0.1"
    env["Q2_PORT"] = str(TEST_PORT)
    env["Q2_HMAC_SECRET"] = TEST_SECRET
    env["Q2_TIMESTAMP_TOLERANCE_MS"] = "5000"

    audit_log = REPORTS_DIR / "q2_security_audit.log"
    if audit_log.exists():
        audit_log.unlink()

    proc = subprocess.Popen(
        ["node", str(ROOT / "server" / "server.js")],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    deadline = time.time() + 8.0
    while time.time() < deadline:
        try:
            r = requests.get(f"{BASE_URL}/health", timeout=0.5)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        proc.kill()
        raise RuntimeError("Q2 Express server failed to start within 8s")

    yield proc
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_positive_chain_and_immediate_replay_rejection_within_150ms(q2_server):
    tx = create_tx()
    payload = {"amount": 750, "description": "Updated settlement", "status": "AUTHORIZED"}
    raw_body, headers = sign_put(tx, payload)

    # First legitimate authenticated PUT
    r1 = requests.put(f"{BASE_URL}/api/transactions/{tx['tx_id']}", data=raw_body, headers=headers, timeout=5)
    assert r1.status_code == 200
    assert r1.json()["status"] == "AUTHORIZED"
    assert r1.json()["amount"] == 750

    # Immediate replay attack with IDENTICAL raw body & auth headers (<= 150 ms window)
    t_replay_start = time.perf_counter()
    r2 = requests.put(f"{BASE_URL}/api/transactions/{tx['tx_id']}", data=raw_body, headers=headers, timeout=5)
    replay_elapsed_ms = (time.perf_counter() - t_replay_start) * 1000.0

    evaluation = evaluate_replay_response(r2.status_code, tx["tx_id"])

    report = {
        "transaction_id": tx["tx_id"],
        "first_put_status": r1.status_code,
        "replay_put_status": r2.status_code,
        "replay_body": r2.json(),
        "replay_elapsed_ms": round(replay_elapsed_ms, 2),
        "within_150ms_window": replay_elapsed_ms <= 150.0,
        "evaluation": evaluation,
    }
    with open(REPORTS_DIR / "q2_replay_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    assert replay_elapsed_ms <= 150.0, f"Replay took {replay_elapsed_ms:.2f}ms (> 150ms)"
    assert r2.status_code == 409
    assert r2.json()["error"] == "REPLAY_DETECTED"
    assert evaluation["alert"] == "REPLAY_BLOCKED"


def test_vulnerability_alert_triggered_if_replay_succeeds():
    alert = evaluate_replay_response(200, "tx-demo-vuln")
    assert alert["severity"] == "HIGH"
    assert alert["alert"] == "HIGH_RISK_DATA_MUTATION_VULNERABILITY"


def test_concurrent_duplicate_requests_cannot_both_succeed(q2_server):
    tx = create_tx()
    payload = {"amount": 900, "status": "CAPTURED"}
    raw_body, headers = sign_put(tx, payload)

    def send_once(_):
        return requests.put(f"{BASE_URL}/api/transactions/{tx['tx_id']}", data=raw_body, headers=headers, timeout=5).status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(send_once, range(2)))

    assert sorted(statuses) == [200, 409], f"Expected [200, 409], got {statuses}"


def test_invalid_signature_rejected(q2_server):
    tx = create_tx()
    payload = {"amount": 600, "status": "AUTHORIZED"}
    raw_body, headers = sign_put(tx, payload, secret="wrong-secret-key")
    r = requests.put(f"{BASE_URL}/api/transactions/{tx['tx_id']}", data=raw_body, headers=headers, timeout=5)
    assert r.status_code == 401
    assert r.json()["error"] == "INVALID_SIGNATURE"


def test_altered_body_rejected(q2_server):
    tx = create_tx()
    payload = {"amount": 600, "status": "AUTHORIZED"}
    _, headers = sign_put(tx, payload)
    tampered_body = json.dumps({"amount": 999999, "status": "AUTHORIZED"}, separators=(",", ":")).encode("utf-8")
    r = requests.put(f"{BASE_URL}/api/transactions/{tx['tx_id']}", data=tampered_body, headers=headers, timeout=5)
    assert r.status_code == 401
    assert r.json()["error"] == "INVALID_SIGNATURE"


def test_expired_timestamp_rejected(q2_server):
    tx = create_tx()
    expired_ts_us = str(int((time.time() - 60) * 1_000_000))
    payload = {"amount": 600, "status": "AUTHORIZED"}
    raw_body, headers = sign_put(tx, payload, timestamp_us=expired_ts_us)
    r = requests.put(f"{BASE_URL}/api/transactions/{tx['tx_id']}", data=raw_body, headers=headers, timeout=5)
    assert r.status_code == 401
    assert r.json()["error"] == "EXPIRED_TIMESTAMP"


def test_missing_challenge_token_rejected(q2_server):
    tx = create_tx()
    payload = {"amount": 600, "status": "AUTHORIZED"}
    raw_body, headers = sign_put(tx, payload)
    del headers["X-Challenge-Token"]
    r = requests.put(f"{BASE_URL}/api/transactions/{tx['tx_id']}", data=raw_body, headers=headers, timeout=5)
    assert r.status_code == 400
    assert r.json()["error"] == "MISSING_AUTH_HEADERS"


def test_invalid_transaction_id_rejected(q2_server):
    r = requests.put(f"{BASE_URL}/api/transactions/does-not-exist-999", json={"amount": 100}, timeout=5)
    assert r.status_code == 404
    assert r.json()["error"] == "TRANSACTION_NOT_FOUND"


def test_audit_log_does_not_expose_secret_key(q2_server):
    audit_log = REPORTS_DIR / "q2_security_audit.log"
    assert audit_log.exists()
    content = audit_log.read_text(encoding="utf-8")
    assert TEST_SECRET not in content
    assert "REPLAY_ATTACK_REJECTED" in content
