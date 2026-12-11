"""Caches for API responses.

The file cache lives outside the repository, in the user's cache directory, because the
responses hold real league data that must never be committed.
"""

import contextlib
import hashlib
import json
import logging
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

logger = logging.getLogger(__name__)


class Cache(Protocol):
    def get(self, key: str, max_age: float) -> object | None:
        """The value stored under `key`, or None if there is none newer than `max_age`."""

    def entry(self, key: str, max_age: float) -> tuple[float, object] | None:
        """When the value under `key` was stored, by the cache's clock, and the value."""

    def set(self, key: str, value: object) -> None:
        """Store a JSON-serializable value under `key`."""


class MemoryCache:
    """A cache that lasts as long as the process."""

    def __init__(self, *, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._entries: dict[str, tuple[float, object]] = {}

    def get(self, key: str, max_age: float) -> object | None:
        found = self.entry(key, max_age)
        return None if found is None else found[1]

    def entry(self, key: str, max_age: float) -> tuple[float, object] | None:
        found = self._entries.get(key)
        if found is None:
            return None
        return found if self._clock() - found[0] < max_age else None

    def set(self, key: str, value: object) -> None:
        self._entries[key] = (self._clock(), value)


class FileCache:
    """A cache of one JSON file per key, shared between runs.

    The cache is optional. A file that cannot be read is a miss, and a value that cannot be
    written is skipped with a warning, so a broken cache never fails the caller.
    """

    def __init__(self, directory: Path, *, clock: Callable[[], float] = time.time) -> None:
        self._directory = directory
        self._clock = clock

    def get(self, key: str, max_age: float) -> object | None:
        found = self.entry(key, max_age)
        return None if found is None else found[1]

    def entry(self, key: str, max_age: float) -> tuple[float, object] | None:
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
        # A value stored as null is a miss, as `get` has always treated it.
        return None if value is None else (float(stored_at), value)

    def set(self, key: str, value: object) -> None:
        entry = {"key": key, "stored_at": self._clock(), "value": value}
        partial: Path | None = None
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            # Write beside the target and rename, so a reader never sees half a file. The
            # name is unique, so two runs storing the same key never share a file.
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=self._directory, suffix=".tmp", delete=False
            ) as file:
                partial = Path(file.name)
                json.dump(entry, file)
            partial.replace(self._path(key))
        except OSError as error:
            logger.warning(
                "Could not write to the cache in %s (%s)", self._directory, type(error).__name__
            )
            if partial is not None:
                with contextlib.suppress(OSError):
                    partial.unlink(missing_ok=True)

    def _path(self, key: str) -> Path:
        return self._directory / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"
