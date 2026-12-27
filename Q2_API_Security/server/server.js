/**
 * Q2 - Local Cryptographic Replay Testing API Server (Node.js + Express)
 *
 * Security Guarantees:
 *   - No hardcoded production secrets; reads Q2_HMAC_SECRET from env
 *     (or generates a temporary CSPRNG secret at startup for isolated local runs).
 *   - Raw request body captured before JSON parsing for exact HMAC-SHA512 verification.
 *   - Constant-time signature verification via crypto.timingSafeEqual().
 *   - Atomic in-memory replay protection (single-threaded Node turn check-and-set)
 *     blocking duplicate challenge tokens and duplicate MACs even under concurrency.
 *   - Never logs secret keys in audit logs.
 */

const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const express = require("express");
require("dotenv").config({ path: path.resolve(__dirname, "../../.env") });

const HOST = process.env.Q2_HOST || "127.0.0.1";
const PORT = parseInt(process.env.Q2_PORT || "3002", 10);
const TIMESTAMP_TOLERANCE_MS = parseInt(process.env.Q2_TIMESTAMP_TOLERANCE_MS || "5000", 10);

// Never hardcode production secrets
const HMAC_SECRET = process.env.Q2_HMAC_SECRET || crypto.randomBytes(32).toString("hex");
const USING_EPHEMERAL_SECRET = !process.env.Q2_HMAC_SECRET;

const REPORTS_DIR = path.resolve(__dirname, "../reports");
fs.mkdirSync(REPORTS_DIR, { recursive: true });
const AUDIT_LOG_PATH = path.join(REPORTS_DIR, "q2_security_audit.log");

// Stateful storage
const transactions = new Map();
const usedChallenges = new Set();
const usedMacs = new Set();
const securityEvents = [];

function auditLog(level, eventType, details = {}) {
  const entry = {
    timestamp: new Date().toISOString(),
    level,
    event: eventType,
    ...details,
  };
  securityEvents.push(entry);
  fs.appendFileSync(AUDIT_LOG_PATH, JSON.stringify(entry) + "\n", "utf8");
}

function getMicrosecondTimestamp() {
  // High-resolution epoch microseconds string (monotonic within process)
  const ms = BigInt(Date.now());
  const hrSubMs = (process.hrtime.bigint() % 1_000_000n) / 1000n;
  return (ms * 1000n + hrSubMs).toString();
}

function computeExpectedMac(rawBodyBuffer, timestampUs, saltSequence, challengeToken) {
  const h = crypto.createHmac("sha512", HMAC_SECRET);
  h.update(rawBodyBuffer);
  h.update("|");
  h.update(String(timestampUs));
  h.update("|");
  h.update(String(saltSequence));
  h.update("|");
  h.update(String(challengeToken));
  return h.digest("hex");
}

function constantTimeHexEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const bufA = Buffer.from(a.toLowerCase(), "utf8");
  const bufB = Buffer.from(b.toLowerCase(), "utf8");
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

const app = express();

// Capture exact raw body bytes for accurate HMAC verification
app.use(
  express.json({
    limit: "64kb",
    verify: (req, _res, buf) => {
      req.rawBody = Buffer.from(buf);
    },
  })
);

app.get("/health", (_req, res) => {
  res.json({
    status: "ok",
    service: "q2-cryptographic-replay-sandbox",
    transactions_count: transactions.size,
    used_challenges_count: usedChallenges.size,
    ephemeral_secret: USING_EPHEMERAL_SECRET,
  });
});

app.get("/api/security-events", (_req, res) => {
  res.json({ count: securityEvents.length, events: securityEvents.slice(-50) });
});

// Step 1: Create initial transaction and issue dynamic challenge token + salt + timestamp
app.post("/api/transactions", (req, res) => {
  const { amount, currency = "INR", description = "Sandbox transfer" } = req.body || {};
  if (typeof amount !== "number" || !Number.isFinite(amount) || amount <= 0) {
    return res.status(400).json({ error: "INVALID_AMOUNT", message: "amount must be a positive number" });
  }

  const txId = crypto.randomUUID();
  const challengeToken = crypto.randomBytes(24).toString("hex");
  const saltSequence = crypto.randomBytes(12).toString("hex");
  const serverTimestampUs = getMicrosecondTimestamp();

  const record = {
    id: txId,
    amount,
    currency,
    description,
    status: "CREATED",
    challengeToken,
    saltSequence,
    createdAtUs: serverTimestampUs,
    updatedAtUs: null,
  };
  transactions.set(txId, record);

  res.set({
    "X-Transaction-Id": txId,
    "X-Challenge-Token": challengeToken,
    "X-Salt-Sequence": saltSequence,
    "X-Server-Timestamp-Us": serverTimestampUs,
  });

  auditLog("INFO", "TRANSACTION_CREATED", { txId, amount, currency });

  return res.status(201).json({
    transactionId: txId,
    status: record.status,
    challengeToken,
    saltSequence,
    serverTimestampUs,
  });
});

// Step 2: Authenticated update with HMAC-SHA512 + timestamp freshness + atomic replay protection
app.put("/api/transactions/:id", (req, res) => {
  const txId = req.params.id;
  const tx = transactions.get(txId);
  if (!tx) {
    auditLog("WARN", "INVALID_TRANSACTION_ID", { txId });
    return res.status(404).json({ error: "TRANSACTION_NOT_FOUND", message: "Invalid transaction ID" });
  }

  const macHeader = req.get("X-Frugal-Mac");
  const challengeHeader = req.get("X-Challenge-Token");
  const timestampUsHeader = req.get("X-Request-Timestamp-Us");
  const saltHeader = req.get("X-Salt-Sequence");

  if (!macHeader || !challengeHeader || !timestampUsHeader || !saltHeader) {
    auditLog("WARN", "MISSING_AUTH_HEADERS", {
      txId,
      hasMac: Boolean(macHeader),
      hasChallenge: Boolean(challengeHeader),
      hasTimestamp: Boolean(timestampUsHeader),
      hasSalt: Boolean(saltHeader),
    });
    return res.status(400).json({
      error: "MISSING_AUTH_HEADERS",
      message: "Required: X-Frugal-Mac, X-Challenge-Token, X-Request-Timestamp-Us, X-Salt-Sequence",
    });
  }

  // Validate replay FIRST for already-consumed MAC/challenge (atomic synchronous check)
  if (usedChallenges.has(challengeHeader) || usedMacs.has(macHeader.toLowerCase())) {
    auditLog("ALERT", "REPLAY_ATTACK_REJECTED", {
      txId,
      reason: usedChallenges.has(challengeHeader) ? "DUPLICATE_CHALLENGE_TOKEN" : "DUPLICATE_MAC",
      macPrefix: macHeader.slice(0, 12),
    });
    return res.status(409).json({
      error: "REPLAY_DETECTED",
      code: "DUPLICATE_NONCE_OR_MAC",
      message: "Duplicate request rejected by atomic replay protection",
    });
  }

  // Verify challenge matches the issued transaction challenge
  if (!constantTimeHexEqual(challengeHeader, tx.challengeToken)) {
    auditLog("WARN", "INVALID_CHALLENGE_TOKEN", { txId });
    return res.status(401).json({ error: "INVALID_CHALLENGE_TOKEN", message: "Challenge token mismatch" });
  }

  // Verify timestamp freshness
  let reqTsUs;
  try {
    reqTsUs = BigInt(timestampUsHeader);
  } catch {
    return res.status(400).json({ error: "INVALID_TIMESTAMP", message: "Timestamp must be integer microseconds" });
  }
  const nowUs = BigInt(Date.now()) * 1000n;
  const skewMs = Number((nowUs > reqTsUs ? nowUs - reqTsUs : reqTsUs - nowUs) / 1000n);
  if (skewMs > TIMESTAMP_TOLERANCE_MS) {
    auditLog("WARN", "EXPIRED_TIMESTAMP", { txId, skewMs, toleranceMs: TIMESTAMP_TOLERANCE_MS });
    return res.status(401).json({
      error: "EXPIRED_TIMESTAMP",
      message: `Timestamp outside allowed window (${skewMs}ms > ${TIMESTAMP_TOLERANCE_MS}ms)`,
    });
  }

  // Compute expected HMAC-SHA512 over raw bytes + timestamp + salt + challenge
  const rawBody = req.rawBody || Buffer.from("");
  const expectedMac = computeExpectedMac(rawBody, timestampUsHeader, saltHeader, challengeHeader);
  if (!constantTimeHexEqual(macHeader, expectedMac)) {
    auditLog("ALERT", "INVALID_HMAC_SIGNATURE", { txId, macPrefix: macHeader.slice(0, 12) });
    return res.status(401).json({
      error: "INVALID_SIGNATURE",
      message: "X-Frugal-Mac HMAC-SHA512 verification failed",
    });
  }

  // Atomic commit: consume nonce & MAC synchronously before returning
  usedChallenges.add(challengeHeader);
  usedMacs.add(macHeader.toLowerCase());

  const { amount, description, status } = req.body || {};
  if (typeof amount === "number" && Number.isFinite(amount) && amount > 0) {
    tx.amount = amount;
  }
  if (typeof description === "string") tx.description = description;
  if (typeof status === "string") tx.status = status;
  tx.updatedAtUs = getMicrosecondTimestamp();

  auditLog("INFO", "TRANSACTION_UPDATED", { txId, newStatus: tx.status, macPrefix: macHeader.slice(0, 12) });

  return res.status(200).json({
    transactionId: txId,
    status: tx.status,
    amount: tx.amount,
    description: tx.description,
    updatedAtUs: tx.updatedAtUs,
  });
});

app.listen(PORT, HOST, () => {
  console.log(`[Q2] Cryptographic Replay Sandbox listening at http://${HOST}:${PORT}`);
  if (USING_EPHEMERAL_SECRET) {
    console.log("[Q2] Notice: Q2_HMAC_SECRET not set; using ephemeral CSPRNG secret for this session.");
  }
});
