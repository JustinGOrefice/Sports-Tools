import pytest

from sports_tools.sleeper.models import NflState
from sports_tools.weekly import week_over


def state(season: str = "2026", week: int = 15) -> NflState:
    return NflState(season=season, season_type="regular", week=week)


@pytest.mark.parametrize("week", [15, 16, 18])
def test_this_week_and_the_later_ones_are_not_over(week: int) -> None:
    assert week_over(state(), 2026, week) is None


def test_an_earlier_week_is_over_and_the_review_grades_it() -> None:
    assert week_over(state(), 2026, 14) == (
        "week 14 of 2026 is over. Each lineup is read as it is set now, so only week 15 and "
        "later can be looked at. `sports-tools review --week 14` grades the lineup you set in "
        "week 14."
    )


def test_every_week_of_an_earlier_season_is_over() -> None:
    expected = (
        "the 2025 season is over. Each lineup is read as it is set now, so only this season "
        "can be looked at. `sports-tools review --season 2025` grades the lineups you set in it."
    )

    assert week_over(state(), 2025, 15) == expected
    assert week_over(state(), 2025, 18) == expected


def test_a_later_season_is_not_over() -> None:
    """In the offseason Sleeper's leagues run a season ahead of its calendar."""
    assert week_over(state(season="2026", week=0), 2027, 1) is None
