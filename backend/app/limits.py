"""Rate limits (sliding one-hour windows, in memory) and quotas, all configurable from the environment."""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque


def _env(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


WORKSPACES_PER_ADDRESS_HOUR = int(_env("LIMIT_WORKSPACES_PER_HOUR", 20))
UPLOADS_PER_WORKSPACE_HOUR = int(_env("LIMIT_UPLOADS_PER_HOUR", 60))
SLICES_PER_WORKSPACE_HOUR = int(_env("LIMIT_SLICES_PER_HOUR", 60))
JOBS_PER_WORKSPACE = int(_env("LIMIT_JOBS_PER_WORKSPACE", 30))
WORKSPACE_IDLE_DAYS = _env("WORKSPACE_IDLE_DAYS", 30)

# The assistant runs on a small Claude budget: sized for judges trying it, not open public use.
ASSISTANT_PER_HOUR = int(_env("ASSISTANT_PER_HOUR", 10))
ASSISTANT_PER_WORKSPACE_DAY = int(_env("ASSISTANT_PER_WORKSPACE_DAY", 20))
ASSISTANT_PER_DAY = int(_env("ASSISTANT_PER_DAY", 150))
ASSISTANT_MAX_ROUNDS = int(_env("ASSISTANT_MAX_ROUNDS", 5))
ASSISTANT_MAX_TOKENS = int(_env("ASSISTANT_MAX_TOKENS", 800))
ASSISTANT_HISTORY = int(_env("ASSISTANT_HISTORY", 10))
ASSISTANT_MAX_CHARS = 2000
TRUST_PROXY = os.environ.get("TRUST_PROXY", "0") == "1"
# Heavy steps (checking an upload, slicing, finding orientations...) at once on the whole server, so a small
# instance cannot run out of memory when several visitors arrive together.
HEAVY_JOBS = max(1, int(_env("HEAVY_JOBS", 1)))
HEAVY_WAIT_S = _env("HEAVY_WAIT_S", 90)
BUSY_MESSAGE = "The server is busy. Try again in a minute."


class TooMany(Exception):
    """Over a rate limit. The message says what and when to try again."""


class RateLimiter:
    def __init__(self, window_s: float = 3600.0):
        self.window = window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, what: str) -> None:
        """Record one use of `key`, or raise TooMany when `limit` uses already fall in the window."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= limit:
                wait = int(q[0] + self.window - now) // 60 + 1
                raise TooMany(f"Too many {what} in the last hour. Try again in about {wait} minutes.")
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class HeavyGate:
    """Lets at most `slots` heavy steps run at once. Re-entrant per thread: a heavy step that calls another (the
    material saver slices) holds one slot. Waiting longer than `wait_s` raises TooMany."""

    def __init__(self, slots: int, wait_s: float):
        self._sem = threading.BoundedSemaphore(slots)
        self._wait = wait_s
        self._local = threading.local()

    def __enter__(self) -> "HeavyGate":
        depth = getattr(self._local, "depth", 0)
        if depth == 0 and not self._sem.acquire(timeout=self._wait):
            raise TooMany(BUSY_MESSAGE)
        self._local.depth = depth + 1
        return self

    def __exit__(self, *_: object) -> None:
        self._local.depth -= 1
        if self._local.depth == 0:
            self._sem.release()

    def __call__(self, fn):  # use as a decorator
        import functools

        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            with self:
                return fn(*args, **kwargs)
        return wrapped


heavy = HeavyGate(HEAVY_JOBS, HEAVY_WAIT_S)
limiter = RateLimiter()
day_limiter = RateLimiter(window_s=86400.0)
