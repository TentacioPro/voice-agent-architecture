"""Sliding-window rate limit per client key, with a bounded number of tracked keys.

When full, it first drops callers whose window has expired, then the least recently seen caller under their
limit. A caller at their limit is never dropped, so a flood of new keys cannot reset them; they are refused
until their window ends. If every tracked caller is at their limit, new callers are refused.
"""

from __future__ import annotations

import time
from collections import OrderedDict, deque
from collections.abc import Callable


class RateLimiter:
    def __init__(self, limit: int, window_s: float, *, max_keys: int, clock: Callable[[], float] = time.time) -> None:
        if limit < 1 or max_keys < 1:
            raise ValueError("limit and max_keys must be at least 1")
        self.limit, self.window_s, self.max_keys, self.clock = limit, window_s, max_keys, clock
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()  # least recently seen first

    def _live(self, hits: deque[float], now: float) -> deque[float]:
        while hits and hits[0] <= now - self.window_s:
            hits.popleft()
        return hits

    def _evict_one(self, now: float) -> bool:
        for key in list(self._hits):
            if len(self._live(self._hits[key], now)) < self.limit:
                del self._hits[key]
                return True
        return False

    def hit(self, key: str) -> bool:
        """Record one request for `key`; True when it is within the limit."""
        now = self.clock()
        hits = self._hits.get(key)
        if hits is not None:
            self._hits.move_to_end(key)
            if len(self._live(hits, now)) >= self.limit:
                return False
            hits.append(now)
            return True
        if len(self._hits) >= self.max_keys and not self._evict_one(now):
            return False
        self._hits[key] = deque([now])
        return True

    def __contains__(self, key: object) -> bool:
        return key in self._hits

    def __len__(self) -> int:
        return len(self._hits)
