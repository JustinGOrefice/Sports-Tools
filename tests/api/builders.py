"""An engine and a service over the made-up league, for the web service's tests.

Nothing here is real league data, and nothing calls an outside service.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from sports_tools.api.app import create_app
from sports_tools.api.engine import FIRST_SEASON, Engine
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset
from sports_tools.sleeper import SleeperClient
from tests.fakes import USER_ID, FakeSleeper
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


class ReviewRecorder(Recorder):
    """Hands the engine the results it is given, for a review, in place of the waiver tests'."""

    def __init__(self, sleeper: FakeSleeper, dataset: Dataset) -> None:
        super().__init__(sleeper)
        self.dataset = dataset

    def datasets(self, seasons: list[int]) -> Dataset:
        self.seasons.append(seasons)
        return self.dataset


def leagues_path(season: int) -> str:
    return f"/user/{USER_ID}/leagues/nfl/{season}"


def leagues_from(sleeper: FakeSleeper, season: int = 2026) -> FakeSleeper:
    """The fake Sleeper with no leagues of the user's before `season`.

    A review asks for the user's leagues of every season back to the first.
    """
    for year in range(FIRST_SEASON, season):
        sleeper.routes[leagues_path(year)] = []
    return sleeper


def make_settings(
    tmp_path: Path, username: str | None = "test_manager", **overrides: Any
) -> Settings:
    """Settings whose every file is in the test's own folder.

    The promotions, the bet log and the bankroll rules default to names in the working
    directory, which in a clone of the repository is where the owner's real ones are. A
    test must never read those, so each is pointed at a file the test makes or leaves out.
    Nothing names a data directory, so no test writes to the owner's store.
    """
    values: dict[str, Any] = {
        "sleeper_username": username,
        "cache_dir": tmp_path / "cache",
        "promos_file": tmp_path / "promos.toml",
        "bets_file": tmp_path / "bets.csv",
        "bankroll_file": tmp_path / "bankroll.toml",
    }
    return Settings(**(values | overrides))


def make_engine(recorder: Recorder, settings: Settings, **stand_ins: Any) -> Engine:
    return Engine(
        settings,
        clients=recorder.clients,
        datasets=recorder.datasets,
        clock=recorder.clock,
        **stand_ins,
    )


def make_client(engine: Engine, web_dir: Path | None = None, **options: Any) -> TestClient:
    """A browser on this machine: the test client asks for the host `localhost`."""
    return TestClient(create_app(engine, web_dir=web_dir, **options), base_url="http://localhost")


# What the web app sends with every POST. A request without it is refused.
FROM_APP = {"X-Sports-Tools": "1"}
