"""What the tool keeps between runs, in one SQLite file in the user's data directory.

So far that is the results of the backtests that were run, so the web app can show the
latest without running one. They are totals built from nflverse's public results. A run
with `--league` names that league in its scoring line, which is why the file lives
outside the repository, like the cache, and is never committed.

The store is optional. A file that cannot be opened or written is a warning and not a
failure, so a broken store never fails a command.
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from sports_tools.config import Settings

logger = logging.getLogger(__name__)

FILE_NAME = "sports-tools.sqlite3"

# The layout of the file. A file with a later one was written by a newer version of the
# tool, and is left alone.
SCHEMA_VERSION = 1

# How many backtest runs are kept. Older ones are dropped as new ones are saved.
KEPT_RUNS = 20

_SCHEMA = """
CREATE TABLE IF NOT EXISTS backtest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    generated TEXT NOT NULL,
    source TEXT NOT NULL,
    payload TEXT NOT NULL
)
"""


class StoreError(Exception):
    """The store could not be read or written."""


class Store:
    """The SQLite file. Each call opens it, does one thing and closes it."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def save_backtest(self, generated: datetime, source: str, payload: str) -> None:
        """Keep a backtest's results, as JSON, and drop the oldest past `KEPT_RUNS`."""
        with self._open() as connection:
            connection.execute(
                "INSERT INTO backtest_runs (generated, source, payload) VALUES (?, ?, ?)",
                (generated.isoformat(), source, payload),
            )
            connection.execute(
                "DELETE FROM backtest_runs WHERE id NOT IN "
                "(SELECT id FROM backtest_runs ORDER BY id DESC LIMIT ?)",
                (KEPT_RUNS,),
            )

    def latest_backtest(self) -> str | None:
        """The results of the last backtest kept, as JSON. None when there is none."""
        if not self.path.exists():
            return None
        with self._open() as connection:
            row = connection.execute(
                "SELECT payload FROM backtest_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return None if row is None else str(row[0])

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as connection, connection:
                version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                if version > SCHEMA_VERSION:
                    raise StoreError(f"{self.path} was written by a newer version of sports-tools.")
                if version < SCHEMA_VERSION:
                    connection.execute(_SCHEMA)
                    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                yield connection
        except (OSError, sqlite3.Error) as error:
            raise StoreError(
                f"the store at {self.path} could not be used ({type(error).__name__})."
            ) from error


def open_store(settings: Settings) -> Store | None:
    """The store the settings name. None when they name no data directory."""
    return None if settings.data_dir is None else Store(settings.data_dir / FILE_NAME)
