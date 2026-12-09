"""Per-user rate limiting and a cap on concurrent generations.

Both are in-process: correct for a single API instance. With several
instances the rate limit moves to a shared store (Redis, or the API gateway:
Azure API Management ``rate-limit-by-key``), and the generation cap becomes
the model server's own queue.
"""

import math
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager


class RateLimiter:
    """Token bucket per key: ``per_minute`` requests, refilled continuously,
    with bursts up to the same number."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic):
        self.capacity = float(per_minute)
        self.refill_per_second = per_minute / 60.0
        self.clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        """Returns (allowed, whole seconds until the next request is allowed).
        The wait is rounded up: a client that honours it is never early."""
        with self._lock:
            # The clock is read under the lock, so a bucket's timestamp never
            # moves backwards (which would give a negative refill).
            now = self.clock()
            tokens, updated = self._buckets.get(key, (self.capacity, now))
            tokens = min(
                self.capacity, tokens + (now - updated) * self.refill_per_second
            )
            if tokens >= 1.0:
                self._buckets[key] = (tokens - 1.0, now)
                return True, 0
            self._buckets[key] = (tokens, now)
            return False, max(1, math.ceil((1.0 - tokens) / self.refill_per_second))


class CapacityError(Exception):
    """No generation slot became free in time, or the waiting line is full."""


class GenerationGate:
    """Bounds concurrent LLM calls. A single GPU serves requests one or two at
    a time; queueing more only raises everyone's latency until timeouts hit.

    Two limits:
    - ``max_concurrent`` generations hold a slot; a request that cannot get a
      slot within ``timeout_seconds`` is rejected (HTTP 503).
    - At most ``max_waiting`` more may wait. Beyond that a request is rejected
      immediately, without occupying a worker.

    Waiting and generating happen on the gate's own thread pool, never on the
    server's shared one: a burst of questions cannot starve authentication,
    feedback or health checks.
    """

    def __init__(self, max_concurrent: int, timeout_seconds: float, max_waiting=8):
        self._semaphore = threading.BoundedSemaphore(max_concurrent)
        self.timeout = timeout_seconds
        self.limit = max_concurrent + max_waiting
        self._admitted = 0
        self._lock = threading.Lock()
        self.executor = ThreadPoolExecutor(
            max_workers=self.limit, thread_name_prefix="generation"
        )

    @contextmanager
    def admission(self):
        """A place in line (running or waiting), or CapacityError at once."""
        with self._lock:
            if self._admitted >= self.limit:
                raise CapacityError
            self._admitted += 1
        try:
            yield
        finally:
            with self._lock:
                self._admitted -= 1

    def __enter__(self):
        if not self._semaphore.acquire(timeout=self.timeout):
            raise CapacityError
        return self

    def __exit__(self, *exc):
        self._semaphore.release()
        return False
