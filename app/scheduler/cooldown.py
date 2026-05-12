"""In-memory cooldown for v0.

Same interface as Redis-backed cooldown — swap implementation at Sprint 6+
without changing call sites.
"""

from __future__ import annotations

import time
from threading import Lock

_store: dict[str, float] = {}
_lock = Lock()


def is_cooling(key: str) -> bool:
    with _lock:
        expires = _store.get(key)
        if expires is None:
            return False
        if expires <= time.time():
            _store.pop(key, None)
            return False
        return True


def remaining_sec(key: str) -> int:
    with _lock:
        expires = _store.get(key)
        if expires is None:
            return 0
        rem = int(expires - time.time())
        return max(0, rem)


def mark(key: str, ttl_sec: int) -> None:
    with _lock:
        _store[key] = time.time() + ttl_sec


def clear(key: str) -> None:
    with _lock:
        _store.pop(key, None)
