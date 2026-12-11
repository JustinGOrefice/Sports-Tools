import logging
from pathlib import Path

import pytest

from sports_tools.sleeper.cache import Cache, FileCache, MemoryCache


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture(params=["memory", "file"])
def cache(request: pytest.FixtureRequest, tmp_path: Path, clock: FakeClock) -> Cache:
    if request.param == "memory":
        return MemoryCache(clock=clock)
    return FileCache(tmp_path / "cache", clock=clock)


def test_returns_what_was_stored(cache: Cache) -> None:
    cache.set("/league/1", {"name": "Synthetic League", "slots": ["QB", "BN"]})

    assert cache.get("/league/1", max_age=60) == {"name": "Synthetic League", "slots": ["QB", "BN"]}


def test_misses_a_key_that_was_never_stored(cache: Cache) -> None:
    assert cache.get("/league/1", max_age=60) is None


def test_misses_a_value_older_than_max_age(cache: Cache, clock: FakeClock) -> None:
    cache.set("/league/1", [1, 2, 3])

    clock.now += 59
    assert cache.get("/league/1", max_age=60) == [1, 2, 3]
    clock.now += 1
    assert cache.get("/league/1", max_age=60) is None


def test_a_new_value_replaces_the_old_one(cache: Cache) -> None:
    cache.set("/state/nfl", {"week": 14})
    cache.set("/state/nfl", {"week": 15})

    assert cache.get("/state/nfl", max_age=60) == {"week": 15}


def test_file_cache_is_shared_between_instances(tmp_path: Path, clock: FakeClock) -> None:
    FileCache(tmp_path, clock=clock).set("/state/nfl", {"week": 15})

    assert FileCache(tmp_path, clock=clock).get("/state/nfl", max_age=60) == {"week": 15}


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[1, 2]",
        '{"key": "/another/key", "stored_at": 1000, "value": 1}',
        '{"key": "/state/nfl", "stored_at": "yesterday", "value": 1}',
    ],
)
def test_file_cache_treats_a_damaged_file_as_a_miss(
    tmp_path: Path, clock: FakeClock, content: str
) -> None:
    cache = FileCache(tmp_path, clock=clock)
    cache.set("/state/nfl", {"week": 15})
    (stored,) = tmp_path.glob("*.json")
    stored.write_text(content, encoding="utf-8")

    assert cache.get("/state/nfl", max_age=60) is None


def test_file_cache_leaves_no_temporary_files(tmp_path: Path, clock: FakeClock) -> None:
    cache = FileCache(tmp_path, clock=clock)

    cache.set("/state/nfl", {"week": 14})
    cache.set("/state/nfl", {"week": 15})

    assert [path.suffix for path in tmp_path.iterdir()] == [".json"]


def test_file_cache_that_cannot_be_written_is_skipped(
    tmp_path: Path, clock: FakeClock, caplog: pytest.LogCaptureFixture
) -> None:
    # A file where the cache directory should be, so the directory cannot be made.
    blocked = tmp_path / "cache"
    blocked.write_text("not a directory", encoding="utf-8")
    cache = FileCache(blocked, clock=clock)

    with caplog.at_level(logging.WARNING):
        cache.set("/state/nfl", {"week": 15})

    assert cache.get("/state/nfl", max_age=60) is None
    assert "Could not write to the cache" in caplog.text
    assert blocked.read_text(encoding="utf-8") == "not a directory"


def test_file_cache_removes_its_temporary_file_when_the_rename_fails(
    tmp_path: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Path, target: Path) -> Path:
        raise PermissionError("the target is in use")

    cache = FileCache(tmp_path, clock=clock)
    cache.set("/state/nfl", {"week": 14})
    monkeypatch.setattr(Path, "replace", refuse)

    cache.set("/state/nfl", {"week": 15})

    assert [path.suffix for path in tmp_path.iterdir()] == [".json"]
    assert cache.get("/state/nfl", max_age=60) == {"week": 14}


def test_an_entry_carries_when_it_was_stored(cache: Cache, clock: FakeClock) -> None:
    cache.set("/players/nfl", {"101": {}})
    stored = clock.now

    clock.now += 30
    assert cache.entry("/players/nfl", max_age=60) == (stored, {"101": {}})
    clock.now += 30
    assert cache.entry("/players/nfl", max_age=60) is None
    assert cache.entry("/state/nfl", max_age=60) is None
