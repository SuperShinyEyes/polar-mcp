"""Core-owned cache contracts and a non-persistent default implementation."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass
from time import monotonic
from typing import Any, Protocol


class AsyncCache(Protocol):
    async def get(self, key: str) -> Any | None: ...

    async def set(self, key: str, value: Any, *, ttl_seconds: int) -> None: ...


@dataclass(slots=True)
class _Entry:
    expires_at: float
    value: Any


class MemoryTTLCache:
    """A process-local cache that cannot leave health data behind on disk."""

    def __init__(self, *, maximum_entries: int = 128) -> None:
        if maximum_entries < 1:
            raise ValueError("maximum_entries must be positive")
        self._maximum_entries = maximum_entries
        self._entries: dict[str, _Entry] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Any | None:
        async with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= monotonic():
                del self._entries[key]
                return None
            return deepcopy(entry.value)

    async def set(self, key: str, value: Any, *, ttl_seconds: int) -> None:
        if ttl_seconds < 1:
            return
        async with self._lock:
            now = monotonic()
            expired = [key for key, entry in self._entries.items() if entry.expires_at <= now]
            for expired_key in expired:
                del self._entries[expired_key]
            if len(self._entries) >= self._maximum_entries and key not in self._entries:
                oldest_key = min(self._entries, key=lambda item: self._entries[item].expires_at)
                del self._entries[oldest_key]
            self._entries[key] = _Entry(now + ttl_seconds, deepcopy(value))

    async def clear(self) -> None:
        async with self._lock:
            self._entries.clear()

