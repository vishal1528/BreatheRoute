"""Bounded in-memory TTL cache with LRU eviction and hit-rate tracking."""

from __future__ import annotations

import hashlib
import json
import time
from collections import OrderedDict
from threading import Lock
from typing import Any, Generic, TypeVar

V = TypeVar("V")


class TTLCache(Generic[V]):
    """Thread-safe bounded in-memory cache with per-entry TTL."""

    def __init__(self, *, ttl_seconds: int, max_entries: int = 256) -> None:
        """Initialize the cache with a fixed TTL and maximum capacity."""
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        if max_entries <= 0:
            raise ValueError("max_entries must be positive")
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._store: OrderedDict[str, tuple[float, V]] = OrderedDict()
        self._lock = Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> V | None:
        """Fetch an unexpired value by key, returning None on miss or expiry."""
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.misses += 1
                return None
            expires_at, value = entry
            if now >= expires_at:
                del self._store[key]
                self.misses += 1
                return None
            self._store.move_to_end(key)
            self.hits += 1
            return value

    def set(self, key: str, value: V) -> None:
        """Insert or update a cached entry and evict oldest entries if full."""
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (expires_at, value)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def clear(self) -> None:
        """Remove all cached entries and reset counters."""
        with self._lock:
            self._store.clear()
            self.hits = 0
            self.misses = 0

    @property
    def hit_rate(self) -> float:
        """Return cache hit ratio between 0.0 and 1.0."""
        with self._lock:
            total = self.hits + self.misses
            return round(self.hits / total, 3) if total > 0 else 0.0

    def __len__(self) -> int:
        """Return current number of stored keys (including unpruned expired ones)."""
        with self._lock:
            return len(self._store)


def stable_hash(payload: dict[str, Any]) -> str:
    """Compute a short deterministic SHA-256 digest for cache keys."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]
