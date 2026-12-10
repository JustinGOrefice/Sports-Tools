from sports_tools.projections.models import Schedule
from tests.fakes import game, log


def test_a_game_knows_each_team_s_opponent_and_expected_points() -> None:
    match = game(3, "KC", "DAL", home_implied=24.0, away_implied=21.0)

    assert match.opponent_of("KC") == "DAL"
    assert match.opponent_of("DAL") == "KC"
    assert match.implied_for("KC") == 24.0
    assert match.implied_for("DAL") == 21.0


def test_a_game_log_is_ordered_by_season_then_week() -> None:
    assert log(17, "KC", "DAL", season=2025).when < log(1, "KC", "DAL").when


def test_the_schedule_finds_a_team_s_game_home_or_away() -> None:
    first, second = game(1, "KC", "DAL"), game(2, "DAL", "KC")
    schedule = Schedule(iter([first, second, game(1, "KC", "DAL", season=2025)]))

    assert schedule.game_for(2026, 1, "KC") is first
    assert schedule.game_for(2026, 1, "DAL") is first
    assert schedule.game_for(2026, 2, "KC") is second
    assert len(schedule.games) == 3


def test_no_game_on_a_bye_or_without_a_team() -> None:
    schedule = Schedule([game(1, "KC", "DAL")])

    assert schedule.game_for(2026, 1, "SEA") is None
    assert schedule.game_for(2026, 2, "KC") is None
    assert schedule.game_for(2026, 1, None) is None


def test_the_schedule_knows_which_weeks_have_games() -> None:
    schedule = Schedule([game(1, "KC", "DAL")])

    assert schedule.has_games(2026, 1)
    assert not schedule.has_games(2026, 2)
    assert not schedule.has_games(2025, 1)
