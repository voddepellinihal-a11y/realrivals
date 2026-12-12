"""Small in-process rate limiter for authentication endpoints.

This process serves the API and the SPA from one Render instance. The counter
is therefore per process; if the app is ever run with more than one worker, it
must be replaced with a shared store (for example Redis) or the effective limit
becomes ``limit * workers``. No passwords, tokens or email addresses are stored
here — only a short-lived key and timestamps.
"""
from collections import defaultdict
from threading import Lock
from time import monotonic

from fastapi import HTTPException

WINDOW_SECONDS = 15 * 60
MAX_REQUESTS = 5

_hits: dict[str, list[float]] = defaultdict(list)
_lock = Lock()


def check_rate_limit(key: str) -> None:
    now = monotonic()
    with _lock:
        recent = [stamp for stamp in _hits[key] if now - stamp < WINDOW_SECONDS]
        if len(recent) >= MAX_REQUESTS:
            raise HTTPException(status_code=429, detail="Too many requests. Try again later.")
        recent.append(now)
        _hits[key] = recent
