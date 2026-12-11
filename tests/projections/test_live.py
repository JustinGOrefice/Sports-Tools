"""A download from nflverse. It is skipped unless asked for:

    uv run pytest -m integration --no-cov

It reads public statistics for a finished season into a temporary directory, and checks that
nflverse still publishes the columns the projections read.
"""

from pathlib import Path

import pytest

from sports_tools.projections.models import POSITIONS
from sports_tools.projections.nflverse import load_dataset
from sports_tools.sleeper.cache import MemoryCache

pytestmark = pytest.mark.integration

SEASON = 2024
REGULAR_SEASON_GAMES = 272


def test_nflverse_publishes_what_the_projections_read(tmp_path: Path) -> None:
    dataset = load_dataset([SEASON], tmp_path / "nflverse", MemoryCache())

    assert len(dataset.logs) > 400
    assert set(dataset.positions.values()) == set(POSITIONS)
    # Most players with statistics are matched to a Sleeper id.
    assert dataset.unmatched < len(dataset.logs) / 10

    scored = {name for logs in dataset.logs.values() for log in logs for name in log.stats}
    assert {"pass_yd", "pass_td", "rush_yd", "rec", "rec_yd", "fum_lost", "fgm", "xpm"} <= scored

    # Nearly every game has a snap share, matched through nflverse's player table.
    logs = [log for player_logs in dataset.logs.values() for log in player_logs]
    assert sum(log.snap_share is not None for log in logs) > len(logs) * 0.9
    assert any(log.snap_share is not None and log.snap_share > 0.9 for log in logs)

    games = dataset.schedule.games
    assert len(games) == REGULAR_SEASON_GAMES
    assert all(game.played and game.kickoff is not None for game in games)
    assert all(game.home_implied is not None and game.away_implied is not None for game in games)
    # nflverse calls the Rams LA, and Sleeper calls them LAR.
    assert dataset.schedule.game_for(SEASON, 1, "LAR") is not None
    assert dataset.schedule.game_for(SEASON, 1, "LA") is None
