"""
Circuit Breaker wrapping Q1 Canvas Interactions.
Handles coordinate drift, stale frames, and browser repaint lags by:
  - Tracking consecutive failures
  - Dynamically refreshing target grid offsets on failure before retry
  - Tripping OPEN once failure_threshold is reached to avoid flaky retry storms
"""

import time
from typing import Callable, Optional, Tuple


class CircuitBreakerOpenError(RuntimeError):
    pass


class CanvasCircuitBreaker:
    def __init__(self, failure_threshold: int = 3, recovery_timeout_ms: int = 1500):
        self.failure_threshold = failure_threshold
        self.recovery_timeout_ms = recovery_timeout_ms
        self.state = "CLOSED"
        self.failure_count = 0
        self.opened_at: Optional[float] = None
        self.offset_recalculations = 0
        self.events = []

    def _log(self, event: str, detail: str = ""):
        self.events.append(
            {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "state": self.state,
                "event": event,
                "detail": detail,
            }
        )

    def _can_attempt(self) -> bool:
        if self.state == "CLOSED":
            return True
        if self.state == "OPEN":
            elapsed_ms = (time.perf_counter() - (self.opened_at or 0)) * 1000
            if elapsed_ms >= self.recovery_timeout_ms:
                self.state = "HALF_OPEN"
                self._log("TRANSITION_HALF_OPEN", f"After {elapsed_ms:.1f}ms")
                return True
            return False
        return True  # HALF_OPEN probe

    def execute_with_offset_recovery(
        self,
        action_fn: Callable[[Tuple[int, int]], dict],
        recalculate_offset_fn: Callable[[], Tuple[int, int]],
        max_retries: int = 2,
    ) -> dict:
        last_error: Optional[Exception] = None

        for attempt in range(max_retries + 1):
            if not self._can_attempt():
                raise CircuitBreakerOpenError("Circuit breaker is OPEN; aborting canvas interaction")

            offset = recalculate_offset_fn()
            if attempt > 0:
                self.offset_recalculations += 1
                self._log("OFFSET_RECALCULATED", f"attempt={attempt}, offset={offset}")

            try:
                result = action_fn(offset)
                if self.state in ("HALF_OPEN", "CLOSED") and self.failure_count > 0:
                    self._log("RECOVERED_CLOSED", f"previous_failures={self.failure_count}")
                self.failure_count = 0
                self.state = "CLOSED"
                return result
            except Exception as exc:
                last_error = exc
                self.failure_count += 1
                self._log("ACTION_FAILED", f"attempt={attempt}, err={exc}")
                if self.failure_count >= self.failure_threshold:
                    self.state = "OPEN"
                    self.opened_at = time.perf_counter()
                    self._log("TRIPPED_OPEN", f"failure_count={self.failure_count}")
                    break

        raise last_error if last_error else RuntimeError("Unknown circuit-breaker failure")
