import pytest

from sports_tools.sleeper.ratelimit import RateLimiter


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_calls_within_the_limit_do_not_wait() -> None:
    time = FakeTime()
    limiter = RateLimiter(3, 60, clock=time.clock, sleep=time.sleep)

    for _ in range(3):
        limiter.acquire()

    assert time.sleeps == []


def test_a_call_over_the_limit_waits_for_the_oldest_to_leave_the_window() -> None:
    time = FakeTime()
    limiter = RateLimiter(2, 60, clock=time.clock, sleep=time.sleep)

    limiter.acquire()
    time.now = 10
    limiter.acquire()
    time.now = 25
    limiter.acquire()

    assert time.sleeps == [35]
    assert time.now == 60


def test_old_calls_leave_the_window() -> None:
    time = FakeTime()
    limiter = RateLimiter(1, 60, clock=time.clock, sleep=time.sleep)

    limiter.acquire()
    time.now = 61
    limiter.acquire()

    assert time.sleeps == []


@pytest.mark.parametrize(("max_calls", "period"), [(0, 60), (5, 0), (5, -1)])
def test_rejects_limits_that_make_no_sense(max_calls: int, period: float) -> None:
    with pytest.raises(ValueError, match="must be"):
        RateLimiter(max_calls, period)
