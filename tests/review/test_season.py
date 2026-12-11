"""A season of lineups, read from a stand-in for Sleeper and replayed on made-up results."""

from typing import Any

import pytest

from sports_tools.projections.models import Dataset
from sports_tools.review.season import (
    BEST_BALL,
    NO_TEAM,
    NO_WEEKS,
    SeasonReview,
    counts,
    past_weeks,
    played_by_week,
    review_season,
)
from sports_tools.sleeper.lineup import fetch_leagues, fetch_lineups
from tests.fakes import USER_ID, FakeSleeper, league_json, standard_dataset
from tests.review.builders import (
    league,
    matchups_path,
    review_dataset,
    review_sleeper,
    rival_json,
    side,
    week_json,
)


@pytest.fixture
def sleeper() -> FakeSleeper:
    return review_sleeper()


def review(
    sleeper: FakeSleeper,
    dataset: Dataset | None = None,
    source: str = "baseline",
    week: int | None = None,
) -> SeasonReview:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    past = past_weeks(dataset or review_dataset(), 2026, source, week)
    return review_season(client, user, lineups, past)


def set_league(sleeper: FakeSleeper, **settings: Any) -> None:
    """Change the settings of the league the test manager has a team in."""
    leagues = sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    leagues[0] = league_json(settings=league_json()["settings"] | settings)


def test_every_week_with_a_lineup_is_reviewed(sleeper: FakeSleeper) -> None:
    report = review(sleeper)

    assert report.season == 2026
    assert report.source == "baseline"
    assert list(report.weeks) == list(range(1, 15))
    team, other = report.teams
    assert team.skipped is None
    assert [week.week for week in team.weeks] == [5, 13, 14]
    assert other.weeks == ()
    assert other.skipped == NO_TEAM


def test_a_week_carries_the_opponent_s_score_when_there_is_one(sleeper: FakeSleeper) -> None:
    lost, won, alone = review(sleeper).teams[0].weeks

    assert (lost.score, lost.opponent_score) == (59.0, 60.0)
    assert (won.score, won.opponent_score) == (67.42, 50.0)
    # The other roster has another matchup id in week 14, so nobody is the opponent.
    assert (alone.score, alone.opponent_score) == (None, None)


def test_the_tool_s_lineup_comes_from_what_was_known_before_the_week(
    sleeper: FakeSleeper,
) -> None:
    lost, won, _ = review(sleeper).teams[0].weeks

    # The projections rate Flex Option above Tad Ender every week.
    (swap,) = lost.tool_swaps
    assert (swap.slot, swap.gain) == ("FLEX", 8.5)
    assert swap.start is not None
    assert swap.start.name == "Flex Option"
    assert swap.confidence is not None
    assert 0.5 < swap.confidence < 0.6
    assert won.tool_swaps == ()
    assert won.best_swaps == ()


def test_a_starter_with_no_statistics_that_week_is_absent(sleeper: FakeSleeper) -> None:
    week = review(sleeper).teams[0].weeks[-1]

    absent, call = week.tool_swaps
    assert absent.absent
    assert absent.sit is not None
    assert absent.sit.name == "Rush Carrier"
    assert absent.gain == 6.0
    assert not call.absent
    assert call.gain == -12.0


def test_a_starter_who_scored_nothing_but_played_is_not_absent(sleeper: FakeSleeper) -> None:
    week = review(sleeper, standard_dataset()).teams[0].weeks[-1]

    # With statistics for him, he is a starter like any other, and nobody is rated higher.
    assert [swap.absent for swap in week.tool_swaps] == [False]


def test_one_week_can_be_asked_for(sleeper: FakeSleeper) -> None:
    report = review(sleeper, week=13)

    assert list(report.weeks) == [13]
    assert [week.week for week in report.teams[0].weeks] == [13]
    # The weeks before it are read too, to know the team was still in the league.
    requested = [path for path in sleeper.requests if "/matchups/" in path]
    assert requested == [matchups_path(week) for week in range(1, 14)]


def test_a_week_that_is_not_finished_reviews_nothing(sleeper: FakeSleeper) -> None:
    report = review(sleeper, week=15)

    assert list(report.weeks) == []
    assert list(report.teams) == []
    assert not [path for path in sleeper.requests if "/matchups/" in path]


def test_the_source_named_makes_the_projections(sleeper: FakeSleeper) -> None:
    baseline = review(sleeper).teams[0].weeks[0]
    model = review(sleeper, source="model")

    assert model.source == "model"
    (swap,) = model.teams[0].weeks[0].tool_swaps
    assert swap.confidence != baseline.tool_swaps[0].confidence


def test_a_best_ball_league_has_no_lineup_to_review(sleeper: FakeSleeper) -> None:
    set_league(sleeper, best_ball=1)

    team = review(sleeper).teams[0]

    assert team.weeks == ()
    assert team.skipped == BEST_BALL
    assert not [path for path in sleeper.requests if "/matchups/" in path]


def test_a_league_without_a_lineup_in_any_finished_week(sleeper: FakeSleeper) -> None:
    for week in (5, 13, 14):
        sleeper.routes[matchups_path(week)] = [rival_json(60.0)]

    team = review(sleeper).teams[0]

    assert team.weeks == ()
    assert team.skipped == NO_WEEKS


def test_a_team_without_players_is_not_reviewed(sleeper: FakeSleeper) -> None:
    # Sleeper empties the roster of a team that has been eliminated.
    sleeper.routes[matchups_path(14)] = [week_json(["0", "0", "0", "0", "0"], {})]

    team = review(sleeper).teams[0]

    assert [week.week for week in team.weeks] == [5, 13]


def test_the_weeks_after_a_team_is_eliminated_are_not_reviewed(sleeper: FakeSleeper) -> None:
    # In a league that drops a team each week, Sleeper empties the roster of a team that
    # is out, and shows players for it again once the league is over.
    sleeper.routes[matchups_path(13)] = [week_json(["0", "0", "0", "0", "0"], {})]

    team = review(sleeper).teams[0]

    assert [week.week for week in team.weeks] == [5]
    assert matchups_path(14) not in sleeper.requests


def test_one_week_after_a_team_is_eliminated_is_not_reviewed(sleeper: FakeSleeper) -> None:
    sleeper.routes[matchups_path(13)] = [week_json(["0", "0", "0", "0", "0"], {})]

    team = review(sleeper, week=14).teams[0]

    assert team.weeks == ()
    assert team.skipped == NO_WEEKS


def test_the_weeks_before_a_team_has_players_do_not_end_the_review(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[matchups_path(2)] = [week_json(["0", "0", "0", "0", "0"], {})]

    team = review(sleeper).teams[0]

    assert [week.week for week in team.weeks] == [5, 13, 14]


def test_a_playoff_week_without_a_game_is_not_reviewed(sleeper: FakeSleeper) -> None:
    set_league(sleeper, playoff_week_start=14)
    for week in (13, 14):
        sleeper.routes[matchups_path(week)][0]["matchup_id"] = None

    team = review(sleeper).teams[0]

    # Week 13 is in the regular season, where a week without an opponent still counts.
    assert [week.week for week in team.weeks] == [5, 13]
    assert team.weeks[-1].opponent_score is None


@pytest.mark.parametrize(
    ("playoff_week_start", "matchup_id", "expected"),
    [
        (15, 1, True),
        (15, None, True),
        (14, 1, True),
        (14, None, False),
        (10, None, False),
        # Sleeper gives 0, or nothing, to a league without playoffs.
        (0, None, True),
        (None, None, True),
    ],
)
def test_which_weeks_count(
    playoff_week_start: int | None, matchup_id: int | None, expected: bool
) -> None:
    settings = {} if playoff_week_start is None else {"playoff_week_start": playoff_week_start}
    matchup = side(["101"], {"101": 10.0}, matchup_id=matchup_id)

    assert counts(league("QB", **settings), matchup, 14) is expected


def test_a_week_without_players_never_counts() -> None:
    assert not counts(league("QB"), side(["0"], {}), 5)


def test_the_players_with_statistics_in_each_week() -> None:
    played = played_by_week(review_dataset(), 2026)

    assert sorted(played) == list(range(1, 15))
    assert "102" in played[13]
    assert "102" not in played[14]
    assert "101" in played[14]
    assert played_by_week(review_dataset(), 2025) == {}
