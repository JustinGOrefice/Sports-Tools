from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from sports_tools.api import engine as engine_module
from sports_tools.api.engine import Engine, NotConfiguredError, NotFoundError, current_time
from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import DATASET_MAX_AGE
from sports_tools.sleeper import SleeperClient
from tests.api.builders import NOW, Recorder, make_engine, make_settings
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, standard_dataset


def test_overview_covers_every_league(engine: Engine) -> None:
    found = engine.overview()

    assert found.user.name == "Test Manager"
    assert found.report.week == 15
    assert found.report.generated == NOW
    assert [team.entry.league.league_id for team in found.report.teams] == [
        LEAGUE_ID,
        OTHER_LEAGUE_ID,
    ]


def test_lineup_and_waivers_cover_one_league(engine: Engine) -> None:
    lineup = engine.lineup(LEAGUE_ID, 16)
    waivers = engine.waivers(LEAGUE_ID)

    assert [team.entry.league.league_id for team in lineup.report.teams] == [LEAGUE_ID]
    assert lineup.report.week == 16
    assert [team.entry.league.league_id for team in waivers.report.teams] == [LEAGUE_ID]
    assert waivers.report.teams[0].advice is not None


def test_an_unknown_league_and_a_week_without_games_are_not_found(engine: Engine) -> None:
    with pytest.raises(NotFoundError, match="no league with that id"):
        engine.waivers("123")
    with pytest.raises(NotFoundError, match="no regular-season games in week 18"):
        engine.lineup(LEAGUE_ID, 18)


def test_no_username_reads_nothing(recorder: Recorder, tmp_path: Path) -> None:
    engine = make_engine(recorder, make_settings(tmp_path, username=None))

    with pytest.raises(NotConfiguredError):
        engine.overview()

    assert recorder.sleeper.requests == []
    assert recorder.seasons == []


def test_the_projections_are_kept_between_requests(recorder: Recorder, engine: Engine) -> None:
    engine.overview()
    engine.lineup(LEAGUE_ID)
    recorder.now += timedelta(seconds=DATASET_MAX_AGE - 1)
    engine.waivers(LEAGUE_ID)

    # Two seasons of results, loaded once.
    assert recorder.seasons == [[2025, 2026]]


def test_the_projections_are_built_again_once_the_results_are_due(
    recorder: Recorder, engine: Engine
) -> None:
    engine.overview()
    recorder.now += timedelta(seconds=DATASET_MAX_AGE)
    engine.overview(15)

    assert recorder.seasons == [[2025, 2026], [2025, 2026]]


def test_each_request_reads_sleeper_through_a_new_client(
    recorder: Recorder, engine: Engine
) -> None:
    engine.overview()
    engine.overview(refresh=True)

    assert recorder.refreshes == [False, True]


def test_a_failed_request_does_not_block_the_next(recorder: Recorder, engine: Engine) -> None:
    with pytest.raises(NotFoundError):
        engine.lineup("123")

    assert engine.overview().report.teams


def test_the_engine_reads_sleeper_and_nflverse_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the test doubles: the client and the loader are the real ones, pointed at
    the cache directory. Neither is allowed to reach the network here."""
    made: list[SleeperClient] = []
    loaded: list[tuple[list[int], Path]] = []

    class OfflineClient(SleeperClient):
        def __init__(self, **kwargs: object) -> None:
            def refuse(request: httpx.Request) -> httpx.Response:
                return httpx.Response(503)

            http = httpx.Client(transport=httpx.MockTransport(refuse), base_url="https://x.test")
            super().__init__(http=http, max_retries=0, **kwargs)  # type: ignore[arg-type]
            self.kwargs = kwargs
            made.append(self)

    def load(seasons: list[int], cache_dir: Path, cache: object) -> Dataset:
        loaded.append((seasons, cache_dir))
        return standard_dataset()

    monkeypatch.setattr(engine_module, "SleeperClient", OfflineClient)
    monkeypatch.setattr(engine_module, "load_dataset", load)
    engine = Engine(make_settings(tmp_path))

    with engine._open_client(True) as first, engine._open_client(False) as second:
        assert first.kwargs["refresh"] is True
        assert second.kwargs["refresh"] is False
        # Every client waits on the same limiter, so requests share Sleeper's allowance.
        assert first.kwargs["limiter"] is second.kwargs["limiter"]
    assert engine._load_dataset([2025, 2026]).logs
    assert loaded == [([2025, 2026], tmp_path / "cache" / "nflverse")]
    assert len(made) == 2


def test_the_clock_has_a_time_zone() -> None:
    assert current_time().tzinfo is not None
