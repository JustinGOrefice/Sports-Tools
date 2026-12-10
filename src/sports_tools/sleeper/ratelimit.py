"""A sliding-window rate limiter."""

import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    """Allows at most `max_calls` in any `period` seconds, sleeping when the window is full."""

    def __init__(
        self,
        max_calls: int,
        period: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_calls < 1:
            raise ValueError("max_calls must be at least 1")
        if period <= 0:
            raise ValueError("period must be positive")
        self._max_calls = max_calls
        self._period = period
        self._clock = clock
        self._sleep = sleep
        self._calls: deque[float] = deque()

    def acquire(self) -> None:
        """Record one call, waiting first if the window has no room for it."""
        now = self._clock()
        self._forget_before(now - self._period)
        if len(self._calls) >= self._max_calls:
            self._sleep(self._calls[0] + self._period - now)
            now = self._clock()
            self._forget_before(now - self._period)
        self._calls.append(now)

    def _forget_before(self, cutoff: float) -> None:
        while self._calls and self._calls[0] <= cutoff:
            self._calls.popleft()
