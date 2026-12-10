"""Caches for API responses.

The file cache lives outside the repository, in the user's cache directory, because the
responses hold real league data that must never be committed.
"""

import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol


class Cache(Protocol):
    def get(self, key: str, max_age: float) -> object | None:
        """The value stored under `key`, or None if there is none newer than `max_age`."""

    def set(self, key: str, value: object) -> None:
        """Store a JSON-serializable value under `key`."""


class MemoryCache:
    """A cache that lasts as long as the process."""

    def __init__(self, *, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._entries: dict[str, tuple[float, object]] = {}

    def get(self, key: str, max_age: float) -> object | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        return value if self._clock() - stored_at < max_age else None

    def set(self, key: str, value: object) -> None:
        self._entries[key] = (self._clock(), value)


class FileCache:
    """A cache of one JSON file per key, shared between runs."""

    def __init__(self, directory: Path, *, clock: Callable[[], float] = time.time) -> None:
        self._directory = directory
        self._clock = clock

    def get(self, key: str, max_age: float) -> object | None:
        try:
            entry = json.loads(self._path(key).read_text(encoding="utf-8"))
        except OSError, ValueError:
            return None
        if not isinstance(entry, dict) or entry.get("key") != key:
            return None
        stored_at = entry.get("stored_at")
        if not isinstance(stored_at, int | float) or self._clock() - stored_at >= max_age:
            return None
        value: object = entry.get("value")
        return value

    def set(self, key: str, value: object) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._path(key)
        entry = {"key": key, "stored_at": self._clock(), "value": value}
        # Write beside the target and rename, so a reader never sees half a file.
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps(entry), encoding="utf-8")
        partial.replace(path)

    def _path(self, key: str) -> Path:
        return self._directory / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"
