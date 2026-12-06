"""Small in-memory limiter for login and signup attempts (single-process deployment).

With several API workers, move this to Redis so all workers share the counts.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class AttemptLimiter:
    def __init__(self, max_attempts: int, window_seconds: float) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        attempts = self._attempts[key]
        while attempts and now - attempts[0] >= self.window_seconds:
            attempts.popleft()
        if not attempts:
            self._attempts.pop(key, None)
            return deque()
        return attempts

    def retry_after(self, key: str) -> int:
        """Seconds until another attempt is allowed; 0 when allowed now."""
        now = time.monotonic()
        with self._lock:
            attempts = self._prune(key, now)
            if len(attempts) < self.max_attempts:
                return 0
            return max(1, int(self.window_seconds - (now - attempts[0])) + 1)

    def record(self, key: str) -> None:
        with self._lock:
            self._attempts[key].append(time.monotonic())

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._attempts.clear()
            else:
                self._attempts.pop(key, None)


# 5 wrong passwords for one account from one address, per 15 minutes.
login_failures = AttemptLimiter(max_attempts=5, window_seconds=15 * 60)
# 50 wrong passwords from one address across any accounts, per 15 minutes.
login_failures_by_ip = AttemptLimiter(max_attempts=50, window_seconds=15 * 60)
# 10 new accounts per address per hour.
signups = AttemptLimiter(max_attempts=10, window_seconds=60 * 60)
