"""The SQLite store, in a folder of the test's own."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sports_tools.config import Settings
from sports_tools.store import FILE_NAME, KEPT_RUNS, SCHEMA_VERSION, Store, StoreError, open_store

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data" / FILE_NAME)


def test_an_empty_store_has_no_backtest_and_makes_no_file(store: Store) -> None:
    assert store.latest_backtest() is None
    assert not store.path.exists()


def test_the_latest_backtest_is_the_last_one_saved(store: Store) -> None:
    store.save_backtest(NOW, "the command line", '{"run": 1}')
    store.save_backtest(NOW + timedelta(hours=1), "the app", '{"run": 2}')

    assert store.latest_backtest() == '{"run": 2}'
    # Another object over the same file reads what the first one wrote.
    assert Store(store.path).latest_backtest() == '{"run": 2}'


def test_only_the_last_runs_are_kept(store: Store) -> None:
    for number in range(KEPT_RUNS + 5):
        store.save_backtest(NOW + timedelta(minutes=number), "the app", f'{{"run": {number}}}')

    with closing(sqlite3.connect(store.path)) as connection:
        rows = connection.execute("SELECT payload FROM backtest_runs ORDER BY id").fetchall()
        version = connection.execute("PRAGMA user_version").fetchone()[0]

    assert len(rows) == KEPT_RUNS
    assert rows[0][0] == '{"run": 5}'
    assert version == SCHEMA_VERSION


def test_a_file_from_a_newer_version_is_left_alone(store: Store) -> None:
    store.save_backtest(NOW, "the app", "{}")
    with closing(sqlite3.connect(store.path)) as connection, connection:
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")

    with pytest.raises(StoreError, match="newer version"):
        store.save_backtest(NOW, "the app", "{}")


def test_a_file_that_is_not_a_database_is_an_error_that_names_no_contents(tmp_path: Path) -> None:
    path = tmp_path / FILE_NAME
    path.write_text("not a database", encoding="utf-8")

    with pytest.raises(StoreError, match="could not be used"):
        Store(path).latest_backtest()


def test_a_folder_that_cannot_be_made_is_an_error(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the folder would go", encoding="utf-8")

    with pytest.raises(StoreError):
        Store(blocker / FILE_NAME).save_backtest(NOW, "the app", "{}")


def test_settings_without_a_data_directory_have_no_store(tmp_path: Path) -> None:
    settings = Settings(sleeper_username=None, cache_dir=tmp_path / "cache")
    assert open_store(settings) is None

    kept = Settings(sleeper_username=None, cache_dir=tmp_path / "cache", data_dir=tmp_path / "data")
    store = open_store(kept)
    assert store is not None
    assert store.path == tmp_path / "data" / FILE_NAME
