"""
app/core/rate_limit.py

Minimal in-memory, fixed-window rate limiter.

Not distributed -- state lives in process memory. That's fine for this
app's current single-process deployment (no Redis/shared cache exists
anywhere else in the stack); if this ever runs behind multiple worker
processes or is scaled horizontally, each process would track its own
independent counters and the effective limit would multiply by the
process count. Swap for a shared-store limiter (e.g. Redis) at that point.
"""

import time
from collections import defaultdict
from threading import Lock

from fastapi import HTTPException, status


class RateLimiter:
    """Allows at most *max_requests* per *window_seconds* for a given key."""

    def __init__(self, max_requests: int, window_seconds: float) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def check(self, key: str) -> None:
        """Raise HTTP 429 if *key* has exceeded its request budget."""
        now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            fresh = [t for t in self._hits[key] if t > cutoff]
            if len(fresh) >= self.max_requests:
                self._hits[key] = fresh
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests -- please slow down and try again shortly.",
                )
            fresh.append(now)
            self._hits[key] = fresh


# Separate limiter instances per protected endpoint so bursts on one don't
# consume another's budget.
login_rate_limiter = RateLimiter(max_requests=10, window_seconds=60)
chat_rate_limiter = RateLimiter(max_requests=20, window_seconds=60)
