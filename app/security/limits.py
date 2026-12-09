"""Per-user rate limiting and a cap on concurrent generations.

Both are in-process: correct for a single API instance. With several
instances the rate limit moves to a shared store (Redis, or the API gateway:
Azure API Management ``rate-limit-by-key``), and the generation cap becomes
the model server's own queue.
"""

import threading
import time
from collections.abc import Callable


class RateLimiter:
    """Token bucket per key: ``per_minute`` requests, refilled continuously,
    with bursts up to the same number."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic):
        self.capacity = float(per_minute)
        self.refill_per_second = per_minute / 60.0
        self.clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, float]:
        """Returns (allowed, seconds until the next request is allowed)."""
        now = self.clock()
        with self._lock:
            tokens, updated = self._buckets.get(key, (self.capacity, now))
            tokens = min(
                self.capacity, tokens + (now - updated) * self.refill_per_second
            )
            if tokens >= 1.0:
                self._buckets[key] = (tokens - 1.0, now)
                return True, 0.0
            self._buckets[key] = (tokens, now)
            return False, (1.0 - tokens) / self.refill_per_second


class CapacityError(Exception):
    """No generation slot became free in time."""


class GenerationGate:
    """Bounds concurrent LLM calls. A single GPU serves requests one or two at
    a time; queueing more only raises everyone's latency until timeouts hit.
    A request that cannot get a slot in time is rejected (HTTP 503) instead of
    piling up."""

    def __init__(self, max_concurrent: int, timeout_seconds: float):
        self._semaphore = threading.BoundedSemaphore(max_concurrent)
        self.timeout = timeout_seconds

    def __enter__(self):
        if not self._semaphore.acquire(timeout=self.timeout):
            raise CapacityError
        return self

    def __exit__(self, *exc):
        self._semaphore.release()
        return False
