"""What the bounded rate limiter does when it is full.

It evicts callers who are idle and under their limit, least recently seen first. A caller over their limit
stays refused until their window ends. If every tracked caller is over their limit, new callers are refused.
Bugs caught: evicting a limited caller, evicting the most recent caller, an over-limit caller refused past
their window, a full limiter admitting new callers by dropping limited ones.
"""

from __future__ import annotations

import pytest

from voice_runtime.studio_platform.studio.ratelimit import RateLimiter

pytestmark = pytest.mark.layer4


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_a_full_limiter_evicts_the_least_recently_seen_caller_under_their_limit():
    clock = Clock()
    rl = RateLimiter(limit=3, window_s=600, max_keys=3, clock=clock)
    for key in ("a", "b", "c"):
        assert rl.hit(key)
        clock.t += 1
    assert rl.hit("a")  # a is now the most recently seen
    clock.t += 1
    assert rl.hit("d")
    assert len(rl) == 3
    assert "b" not in rl, "the least recently seen caller under their limit was kept"
    assert "a" in rl and "c" in rl and "d" in rl


def test_a_caller_over_their_limit_is_never_evicted_and_is_refused_until_the_window_ends():
    clock = Clock()
    rl = RateLimiter(limit=2, window_s=600, max_keys=2, clock=clock)
    assert rl.hit("limited") and rl.hit("limited")
    assert not rl.hit("limited")
    clock.t += 1
    assert rl.hit("x")
    assert rl.hit("y")  # evicts x, the only caller under its limit
    assert "limited" in rl
    assert not rl.hit("limited")
    clock.t += 600
    assert rl.hit("limited"), "a caller stayed refused past their window"


def test_new_callers_are_refused_when_every_tracked_caller_is_over_their_limit():
    clock = Clock()
    rl = RateLimiter(limit=1, window_s=600, max_keys=2, clock=clock)
    assert rl.hit("a") and rl.hit("b")
    assert not rl.hit("c"), "a full limiter admitted a new caller"
    assert len(rl) == 2 and "c" not in rl
    clock.t += 600
    assert rl.hit("c"), "expired entries were not reclaimed"
