"""
Fibonacci-based Network Jitter Model for Q1 WebSocket Interception.
Formula:
    Delay = min(base_ms * Fibonacci(step), max_ms)
Default:
    base_ms = 1000, max_ms = 8000
Sequence (1-indexed):
    step 1 -> 1000 ms
    step 2 -> 1000 ms
    step 3 -> 2000 ms
    step 4 -> 3000 ms
    step 5 -> 5000 ms
    step 6 -> 8000 ms (capped)
    step 7+ -> 8000 ms (capped)
"""


def fibonacci_number(step: int) -> int:
    if step <= 0:
        raise ValueError("Fibonacci step must be >= 1")
    a, b = 1, 1
    for _ in range(step - 1):
        a, b = b, a + b
    return a


class FibonacciJitterModel:
    def __init__(self, base_delay_ms: int = 1000, max_delay_ms: int = 8000):
        self.base_delay_ms = base_delay_ms
        self.max_delay_ms = max_delay_ms
        self._step = 0
        self.history = []

    def delay_for_step(self, step: int) -> int:
        raw = self.base_delay_ms * fibonacci_number(step)
        return min(raw, self.max_delay_ms)

    def next_delay_ms(self) -> int:
        self._step += 1
        delay = self.delay_for_step(self._step)
        self.history.append({"step": self._step, "delay_ms": delay})
        return delay

    def reset(self):
        self._step = 0
        self.history.clear()
