"""In-process sliding-window limiter for login attempts, keyed by IP + email.
Single-process deployment in Phase 1; moves to Redis with the Phase 2 workers."""

import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self, attempts: int, window_seconds: int) -> None:
        self.attempts = attempts
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._hits[key]
        while hits and now - hits[0] > self.window:
            hits.popleft()
        return hits

    def is_limited(self, key: str) -> bool:
        return len(self._prune(key, time.monotonic())) >= self.attempts

    def hit(self, key: str) -> None:
        now = time.monotonic()
        self._prune(key, now).append(now)

    def reset(self, key: str | None = None) -> None:
        if key is None:
            self._hits.clear()
        else:
            self._hits.pop(key, None)
