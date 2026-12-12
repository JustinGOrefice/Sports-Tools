from typing import Any

import pytest
from pydantic import ValidationError

from sports_tools.lineup.confidence import chance_to_outscore
from sports_tools.lineup.matchup import Basis, Entry, Side
from sports_tools.lineup.playoffs import (
    round_chance,
    round_weeks,
    scored,
    title_odds,
    title_path,
)
from sports_tools.sleeper.models import TWO_WEEK_FINAL, TWO_WEEK_ROUNDS, BracketMatch

WEEKS = {1: (15,), 2: (16,), 3: (17,)}


def match(round_number: int, number: int, **sides: Any) -> BracketMatch:
    """A match as Sleeper sends it: `t1=3`, `t1_from={"w": 1}`, `w=3` and so on."""
    return BracketMatch.model_validate({"r": round_number, "m": number} | sides)


def six_teams(**decided: dict[str, Any]) -> list[BracketMatch]:
    """The six-team bracket of Sleeper's documentation, with made-up teams 1 to 6.

    Teams 1 and 2 have a bye in round 1. The games for fifth and third place come from losers.
    `decided` adds fields to a match by its number, such as `m1={"w": 3, "l": 6}`.
    """
    matches = [
        {"r": 1, "m": 1, "t1": 3, "t2": 6},
        {"r": 1, "m": 2, "t1": 4, "t2": 5},
        {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 1}},
        {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 2}},
        {"r": 2, "m": 5, "t1_from": {"l": 1}, "t2_from": {"l": 2}, "p": 5},
        {"r": 3, "m": 6, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
        {"r": 3, "m": 7, "t1_from": {"l": 3}, "t2_from": {"l": 4}, "p": 3},
    ]
    return [
        BracketMatch.model_validate(found | decided.get(f"m{found['m']}", {})) for found in matches
    ]


def lower_wins(weeks: tuple[int, ...], first: int, second: int) -> float:
    """The team with the lower roster id wins three times in four."""
    return 0.75 if first < second else 0.25


@pytest.mark.parametrize(
    ("round_type", "expected"),
    [
        (None, {1: (15,), 2: (16,), 3: (17,)}),
        (0, {1: (15,), 2: (16,), 3: (17,)}),
        (TWO_WEEK_FINAL, {1: (15,), 2: (16,), 3: (17, 18)}),
        (TWO_WEEK_ROUNDS, {1: (15, 16), 2: (17, 18), 3: (19, 20)}),
    ],
)
def test_a_round_lasts_one_week_or_two(
    round_type: int | None, expected: dict[int, tuple[int, ...]]
) -> None:
    assert round_weeks(15, round_type, 3) == expected


def test_the_title_path_leaves_out_the_games_teams_reach_by_losing() -> None:
    # Sleeper lists the matches in order, but nothing here should rest on that.
    bracket = list(reversed(six_teams()))

    assert [found.number for found in title_path(bracket)] == [1, 2, 3, 4, 6]


def test_a_source_written_where_the_team_would_be_is_read_as_a_source() -> None:
    # Sleeper's documentation also shows a side's source in place of its team.
    found = match(2, 3, t1=1, t2={"w": 1})

    assert found.team2 is None
    assert found.team2_from is not None
    assert found.team2_from.winner == 1
    assert found.teams == (1,)


def test_a_side_with_its_source_given_twice_keeps_the_source() -> None:
    found = match(2, 3, t1=1, t2={"w": 1}, t2_from={"w": 2})

    assert found.team2_from is not None
    assert found.team2_from.winner == 2


def test_a_match_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(ValidationError):
        BracketMatch.model_validate([1, 2])


def test_each_team_s_chance_follows_it_through_the_bracket() -> None:
    odds = title_odds(title_path(six_teams()), WEEKS, lower_wins)

    # Team 1 has a bye, then is the lower id in every match it can play.
    assert odds.title(1) == pytest.approx(0.75 * 0.75)
    # Team 2 too, but it meets team 1 in the final three times in four.
    assert odds.title(2) == pytest.approx(0.75 * (0.75 * 0.25 + 0.25 * 0.75))
    assert odds.title(3) == pytest.approx(0.75 * 0.25 * 0.375)
    assert odds.title(6) == pytest.approx(0.25 * 0.25 * 0.25)
    assert sum(odds.title(team) for team in range(1, 7)) == pytest.approx(1.0)
    assert odds.reach_final(1) == pytest.approx(0.75)
    assert odds.contenders() == [1, 2, 3, 4, 5, 6]


def test_the_next_match_names_who_may_be_met_there() -> None:
    odds = title_odds(title_path(six_teams()), WEEKS, lower_wins)

    semifinal = odds.next_match(1)
    assert semifinal is not None
    assert semifinal.match.number == 3
    assert semifinal.weeks == (16,)
    assert semifinal.opponents(1) == pytest.approx({3: 0.75, 6: 0.25})
    assert semifinal.chance(1) == pytest.approx(0.75)
    # Team 3 must win round 1 to be there, and then wins it a time in four.
    assert semifinal.chance(3) == pytest.approx(0.25)
    assert semifinal.opponents(3) == {1: 1.0}
    assert semifinal.chance(4) is None
    assert semifinal.opponents(4) == {}
    first_round = odds.next_match(3)
    assert first_round is not None
    assert first_round.match.number == 1


def test_each_round_is_judged_over_its_own_weeks() -> None:
    asked: list[tuple[tuple[int, ...], int, int]] = []

    def record(weeks: tuple[int, ...], first: int, second: int) -> float:
        asked.append((weeks, first, second))
        return 0.5

    title_odds(title_path(six_teams()), {1: (14, 15), 2: (16,), 3: (17,)}, record)

    assert asked[0] == ((14, 15), 3, 6)
    assert ((16,), 1, 3) in asked
    assert ((17,), 1, 2) in asked


def test_a_decided_match_sends_its_winner_on() -> None:
    bracket = six_teams(m1={"w": 3, "l": 6}, m3={"t2": 3})

    odds = title_odds(title_path(bracket), WEEKS, lower_wins)

    assert odds.title(6) == 0.0
    assert not odds.alive(6)
    assert odds.next_match(6) is None
    assert odds.matches[0].decided
    assert odds.next_match(3) is odds.matches[2]
    assert odds.title(3) == pytest.approx(0.25 * 0.375)


def test_once_the_final_is_decided_its_winner_has_the_title() -> None:
    bracket = six_teams(
        m1={"w": 3, "l": 6},
        m2={"w": 4, "l": 5},
        m3={"t2": 3, "w": 1, "l": 3},
        m4={"t2": 4, "w": 4, "l": 2},
        m6={"t1": 1, "t2": 4, "w": 4, "l": 1},
    )

    odds = title_odds(title_path(bracket), WEEKS, lower_wins)

    assert odds.title(4) == 1.0
    assert odds.title(1) == 0.0
    assert odds.final.decided
    assert not odds.alive(4)
    assert odds.contenders() == []


def test_a_side_nobody_fills_is_a_bye() -> None:
    bracket = [match(1, 1, t1=1), match(2, 2, t1_from={"w": 1}, t2=2)]

    odds = title_odds(title_path(bracket), {1: (15,), 2: (16,)}, lower_wins)

    assert odds.matches[0].winning == {1: 1.0}
    assert odds.title(1) == pytest.approx(0.75)


def projected(points: float, spread: float) -> Side:
    return Side("Made-up", (Entry("QB", None, Basis.PROJECTED, points, spread),))


def test_a_round_over_two_weeks_adds_them() -> None:
    weeks = [
        (projected(20.0, 5.0), projected(10.0, 5.0)),
        (projected(10.0, 5.0), projected(14.0, 5.0)),
    ]

    # The gap over both weeks is 10 - 4 = 6, with a variance of 50 + 50.
    assert round_chance(weeks) == pytest.approx(chance_to_outscore(6.0, 10.0, 0.0, 0.0))


def test_a_round_with_points_to_come_is_never_certain() -> None:
    far_behind = [(projected(10.0, 1.0), projected(200.0, 1.0))]

    assert 0.0 < round_chance(far_behind) < 1e-9
    assert 1.0 - 1e-9 < round_chance([(second, first) for first, second in far_behind]) < 1.0


def test_a_week_already_played_counts_at_its_points() -> None:
    week = scored("Made-up", 101.5)

    assert week.points == 101.5
    assert week.spread == 0.0
    assert round_chance([(week, scored("Rival", 90.0)), (scored("Made-up", 70.0), week)]) == 0.0
