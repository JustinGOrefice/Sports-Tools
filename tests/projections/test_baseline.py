import pytest

from sports_tools.projections.baseline import Baseline, BaselineConfig
from sports_tools.projections.models import Dataset, Game, GameLog, Schedule
from tests.fakes import game, log

# A configuration that does nothing but average, so each rule can be tested on its own.
PLAIN = BaselineConfig(decay=1.0, last_season=1.0, prior_games=0.0)


def dataset(
    logs: dict[str, list[GameLog]], games: list[Game], positions: dict[str, str] | None = None
) -> Dataset:
    return Dataset(logs, positions or dict.fromkeys(logs, "WR"), Schedule(games))


def weeks(count: int, home: str = "KC", away: str = "DAL", **fields: float) -> list[Game]:
    return [game(week, home, away, **fields) for week in range(1, count + 1)]


def test_projects_the_average_of_past_games() -> None:
    logs = {"1": [log(1, "KC", "DAL", rec_yd=40.0, rec=4.0), log(2, "KC", "DAL", rec_yd=80.0)]}
    baseline = Baseline(dataset(logs, weeks(3)), PLAIN)

    projection = baseline.project_week(2026, 3)["1"]

    assert projection.stats == pytest.approx({"rec_yd": 60.0, "rec": 2.0})
    assert projection.games == 2
    assert projection.opponent == "DAL"
    assert projection.matchup == 1.0
    assert projection.position == "WR"


def test_later_games_count_for_more() -> None:
    logs = {"1": [log(1, "KC", "DAL", rec_yd=10.0), log(2, "KC", "DAL", rec_yd=20.0)]}
    config = BaselineConfig(decay=0.5, last_season=1.0, prior_games=0.0)

    projection = Baseline(dataset(logs, weeks(3)), config).project_week(2026, 3)["1"]

    # The latest game has weight 1 and the one before it 0.5.
    assert projection.stats["rec_yd"] == pytest.approx((20.0 + 0.5 * 10.0) / 1.5)


def test_last_season_counts_for_less() -> None:
    logs = {
        "1": [log(17, "KC", "DAL", season=2025, rec_yd=100.0), log(1, "KC", "DAL", rec_yd=40.0)]
    }
    config = BaselineConfig(decay=1.0, last_season=0.5, prior_games=0.0)

    projection = Baseline(dataset(logs, weeks(2)), config).project_week(2026, 2)["1"]

    assert projection.stats["rec_yd"] == pytest.approx((40.0 + 0.5 * 100.0) / 1.5)


def test_only_games_before_the_week_and_back_to_last_season_are_used() -> None:
    logs = {
        "1": [
            log(10, "KC", "DAL", season=2024, rec_yd=500.0),
            log(1, "KC", "DAL", rec_yd=40.0),
            log(2, "KC", "DAL", rec_yd=60.0),
            log(3, "KC", "DAL", rec_yd=900.0),
        ]
    }
    baseline = Baseline(dataset(logs, weeks(3)), PLAIN)

    projection = baseline.project_week(2026, 3)["1"]

    assert projection.stats["rec_yd"] == pytest.approx(50.0)
    assert projection.games == 2


def test_uses_no_more_than_the_latest_games() -> None:
    logs = {"1": [log(week, "KC", "DAL", rec_yd=float(week)) for week in range(1, 6)]}
    config = BaselineConfig(decay=1.0, last_season=1.0, prior_games=0.0, max_games=2)

    projection = Baseline(dataset(logs, weeks(6)), config).project_week(2026, 6)["1"]

    assert projection.stats["rec_yd"] == pytest.approx(4.5)
    assert projection.games == 2


def test_a_short_history_is_pulled_towards_the_position_average() -> None:
    logs = {
        "new": [log(2, "KC", "DAL", rec_yd=100.0)],
        "regular": [log(1, "DAL", "KC", rec_yd=40.0), log(2, "DAL", "KC", rec_yd=40.0)],
    }
    config = BaselineConfig(decay=1.0, last_season=1.0, prior_games=1.0)

    projections = Baseline(dataset(logs, weeks(3)), config).project_week(2026, 3)

    # The position averages 60 yards a game over its three games.
    assert projections["new"].stats["rec_yd"] == pytest.approx((100.0 + 60.0) / 2)
    assert projections["regular"].stats["rec_yd"] == pytest.approx((80.0 + 60.0) / 3)


def test_the_position_average_is_kept_apart_by_position() -> None:
    logs = {
        "wr": [log(1, "KC", "DAL", rec_yd=50.0)],
        "qb": [log(1, "KC", "DAL", pass_yd=250.0)],
    }
    config = BaselineConfig(decay=1.0, last_season=1.0, prior_games=1.0)
    data = dataset(logs, weeks(2), {"wr": "WR", "qb": "QB"})

    projections = Baseline(data, config).project_week(2026, 2)

    assert projections["wr"].stats == pytest.approx({"rec_yd": 50.0})
    assert projections["qb"].stats == pytest.approx({"pass_yd": 250.0})


def test_scales_with_the_points_expected_from_the_team() -> None:
    games = [
        game(1, "KC", "DAL", home_implied=20.0, away_implied=20.0),
        game(2, "KC", "DAL", home_implied=21.0, away_implied=19.0),
    ]
    logs = {
        "home": [log(1, "KC", "DAL", pass_yd=200.0, pass_int=1.0)],
        "away": [log(1, "DAL", "KC", pass_yd=200.0, pass_int=1.0)],
    }

    projections = Baseline(dataset(logs, games), PLAIN).project_week(2026, 2)

    assert projections["home"].matchup == pytest.approx(1.05)
    assert projections["home"].stats["pass_yd"] == pytest.approx(210.0)
    assert projections["away"].matchup == pytest.approx(0.95)
    # Interceptions do not rise and fall with expected points.
    assert projections["home"].stats["pass_int"] == pytest.approx(1.0)


@pytest.mark.parametrize(("expected", "matchup"), [(40.0, 1.1), (10.0, 0.9)])
def test_the_adjustment_for_expected_points_is_limited(expected: float, matchup: float) -> None:
    games = [
        game(1, "KC", "DAL", home_implied=20.0, away_implied=20.0),
        game(2, "KC", "DAL", home_implied=expected, away_implied=20.0),
    ]
    logs = {"1": [log(1, "KC", "DAL", pass_yd=200.0)]}

    projection = Baseline(dataset(logs, games), PLAIN).project_week(2026, 2)["1"]

    assert projection.matchup == pytest.approx(matchup)


def test_no_adjustment_without_betting_lines_for_the_past_games() -> None:
    games = [game(1, "KC", "DAL"), game(2, "KC", "DAL", home_implied=30.0, away_implied=20.0)]
    logs = {"1": [log(1, "KC", "DAL", pass_yd=200.0)]}

    assert Baseline(dataset(logs, games), PLAIN).project_week(2026, 2)["1"].matchup == 1.0


def test_a_player_on_a_bye_or_without_past_games_is_not_projected() -> None:
    logs = {
        "bye": [log(1, "SEA", "NYJ", rec_yd=50.0)],
        "debut": [log(2, "KC", "DAL", rec_yd=50.0)],
        "plays": [log(1, "KC", "DAL", rec_yd=50.0)],
    }
    games = [game(1, "KC", "DAL"), game(1, "SEA", "NYJ"), game(2, "KC", "DAL")]

    assert set(Baseline(dataset(logs, games), PLAIN).project_week(2026, 2)) == {"plays"}


def test_current_teams_decide_the_next_game() -> None:
    logs = {
        "traded": [log(1, "KC", "DAL", rec_yd=50.0)],
        "released": [log(1, "KC", "DAL", rec_yd=50.0)],
        "unlisted": [log(1, "KC", "DAL", rec_yd=50.0)],
    }
    games = [game(1, "KC", "DAL"), game(2, "KC", "DAL"), game(2, "SEA", "NYJ")]
    baseline = Baseline(dataset(logs, games), PLAIN)

    projections = baseline.project_week(2026, 2, {"traded": "NYJ", "released": None})

    assert projections["traded"].opponent == "SEA"
    assert "released" not in projections
    # A player the caller says nothing about stays on the team he last played for.
    assert projections["unlisted"].opponent == "DAL"


def test_projections_for_a_week_are_computed_once() -> None:
    logs = {"1": [log(1, "KC", "DAL", rec_yd=50.0)]}
    baseline = Baseline(dataset(logs, weeks(2)))

    assert baseline.project_week(2026, 2) is baseline.project_week(2026, 2)
    assert baseline.project_week(2026, 2, {"1": "KC"}) is not baseline.project_week(2026, 2)
