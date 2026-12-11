"""An engine and a service over the made-up league, for the web service's tests.

Nothing here is real league data, and nothing calls an outside service.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from sports_tools.api.app import create_app
from sports_tools.api.engine import Engine
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset
from sports_tools.sleeper import SleeperClient
from tests.fakes import FakeSleeper
from tests.waivers.builders import waiver_dataset

# The Thursday before week 15's games, which kick off on Sunday 2026-12-20.
NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


class Recorder:
    """Counts what an engine asks for, and hands it the made-up league and results."""

    def __init__(self, sleeper: FakeSleeper) -> None:
        self.sleeper = sleeper
        self.refreshes: list[bool] = []
        self.seasons: list[list[int]] = []
        self.now = NOW

    @contextmanager
    def clients(self, refresh: bool) -> Iterator[SleeperClient]:
        self.refreshes.append(refresh)
        with self.sleeper.client() as client:
            yield client

    def datasets(self, seasons: list[int]) -> Dataset:
        self.seasons.append(seasons)
        return waiver_dataset()

    def clock(self) -> datetime:
        return self.now


def make_settings(tmp_path: Path, username: str | None = "test_manager") -> Settings:
    return Settings(sleeper_username=username, cache_dir=tmp_path / "cache")


def make_engine(recorder: Recorder, settings: Settings) -> Engine:
    return Engine(
        settings, clients=recorder.clients, datasets=recorder.datasets, clock=recorder.clock
    )


def make_client(engine: Engine, web_dir: Path | None = None) -> TestClient:
    """A browser on this machine: the test client asks for the host `localhost`."""
    return TestClient(create_app(engine, web_dir=web_dir), base_url="http://localhost")
