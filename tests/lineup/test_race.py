import math
from typing import Any

import pytest

from sports_tools.lineup.playoffs import title_odds, title_path
from sports_tools.lineup.race import (
    UNSETTLED,
    Game,
    RaceOdds,
    RaceWeek,
    Record,
    Score,
    games_left,
    race_odds,
    reseed,
    seeded_in_order,
    seeded_title,
    seeds,
    settled,
)
from sports_tools.sleeper.models import BracketMatch

# Few runs keep the tests quick. A chance near one half is then within about three
# percentage points, nineteen times in twenty.
RUNS = 1_000


def week(
    games: list[tuple[int, int]],
    scores: dict[int, Score],
    *,
    number: int = 14,
    median: bool = False,
    covariance: float = 0.0,
) -> RaceWeek:
    return RaceWeek(
        number, scores, [Game(one, other, covariance) for one, other in games], median=median
    )


def even(*teams: int, points: float = 100.0, spread: float = 20.0) -> dict[int, Score]:
    """Every team expected to score the same, with the same spread."""
    return dict.fromkeys(teams, Score(points, spread))


def test_a_record_counts_a_tie_as_half_a_win_and_reads_as_sleeper_writes_it() -> None:
    assert Record(8, 5, 0, 1450.0).text == "8-5"
    assert Record(8, 4, 1, 1450.0).text == "8-4-1"
    assert Record(8, 4, 1, 1450.0).won == 8.5


def test_seeds_rank_by_record_then_points_then_roster() -> None:
    records = {
        1: Record(7, 6, 0, 1300.0),
        2: Record(9, 4, 0, 1200.0),
        3: Record(7, 6, 0, 1400.0),
        4: Record(6, 6, 1, 1500.0),
        5: Record(7, 6, 0, 1300.0),
    }

    assert seeds(records) == [2, 3, 1, 5, 4]


def test_games_left_count_the_games_against_the_median() -> None:
    weeks = [
        week([(1, 2)], even(1, 2, 3, 4), median=True),
        week([(1, 3)], even(1, 2, 3, 4), number=15),
    ]

    assert [games_left(team, weeks) for team in (1, 2, 3, 4)] == [3, 2, 2, 1]


def test_wins_alone_settle_a_place_only_when_nobody_can_catch_up() -> None:
    records = {
        1: Record(10, 3, 0, 1400.0),
        2: Record(9, 4, 0, 1300.0),
        3: Record(8, 5, 0, 1500.0),
        4: Record(6, 7, 0, 1600.0),
    }
    one_week = [week([(1, 4), (2, 3)], even(1, 2, 3, 4))]

    # Only the 9-4 team can reach the leader's 10 wins, so the leader is sure of two places;
    # the 6-7 team can reach 7 wins, and two teams have more already.
    assert settled(records, one_week, 2) == {1: True, 4: False}
    # Two teams can still reach 10 wins, so nobody is sure of the one bye.
    assert settled(records, one_week, 1) == {4: False, 3: False}


def test_an_even_game_for_the_last_place_is_a_coin_flip() -> None:
    records = {1: Record(9, 4, 0, 1400.0), 2: Record(7, 6, 0, 1300.0), 3: Record(7, 6, 0, 1300.0)}
    weeks = [week([(2, 3)], even(1, 2, 3))]

    odds = race_odds(records, weeks, 2, runs=RUNS)

    # The leader is sure of a place; the game decides the other.
    assert odds.made[1] == 1.0
    assert odds.made[2] == pytest.approx(0.5, abs=0.05)
    assert odds.made[2] + odds.made[3] == pytest.approx(1.0)
    assert odds.bye == {}


def test_a_decided_week_is_not_shown_as_settled_unless_the_wins_settle_it() -> None:
    # The games are over and team 2 won, but the standings have not counted them yet.
    records = {1: Record(7, 6, 0, 1300.0), 2: Record(7, 6, 0, 1300.0)}
    scores = {1: Score(90.0, 0.0), 2: Score(110.0, 0.0)}

    odds = race_odds(records, [week([(1, 2)], scores)], 1, runs=RUNS)

    assert odds.made == {1: UNSETTLED, 2: 1.0 - UNSETTLED}


def test_points_scored_break_a_tie_in_wins() -> None:
    # Neither plays the other, and each is sure to win its game, so the points decide it.
    records = {
        1: Record(7, 6, 0, 1300.0),
        2: Record(7, 6, 0, 1295.0),
        3: Record(3, 10, 0, 1000.0),
        4: Record(3, 10, 0, 1000.0),
    }
    scores = {1: Score(100.0, 0.0), 2: Score(110.0, 0.0), 3: Score(0.0, 0.0), 4: Score(0.0, 0.0)}

    odds = race_odds(records, [week([(1, 3), (2, 4)], scores)], 1, runs=RUNS)

    assert odds.made == {1: UNSETTLED, 2: 1.0 - UNSETTLED, 3: 0.0, 4: 0.0}


def test_two_scores_linked_in_full_move_together() -> None:
    records = {1: Record(7, 6, 0, 1300.0), 2: Record(7, 6, 0, 1300.0)}
    scores = {1: Score(101.0, 10.0), 2: Score(100.0, 10.0)}

    apart = race_odds(records, [week([(1, 2)], scores)], 1, runs=RUNS)
    linked = race_odds(records, [week([(1, 2)], scores, covariance=100.0)], 1, runs=RUNS)

    # Apart, a one-point edge with a spread of about 14 on the gap is barely better than even.
    expected = 0.5 * (1 + math.erf(1 / (math.sqrt(200) * math.sqrt(2))))
    assert apart.made[1] == pytest.approx(expected, abs=0.05)
    # Linked in full, the gap is always one point.
    assert linked.made[1] == 1.0 - UNSETTLED


def test_the_top_half_wins_against_the_median() -> None:
    records = {team: Record(7, 6, 0, 1300.0) for team in (1, 2, 3, 4)}
    scores = {1: Score(120.0, 0.0), 2: Score(110.0, 0.0), 3: Score(90.0, 0.0), 4: Score(80.0, 0.0)}

    # No games between the teams, only the median: the two best scores win.
    odds = race_odds(records, [week([], scores, median=True)], 2, 1, runs=RUNS)

    assert odds.made == {1: 1.0 - UNSETTLED, 2: 1.0 - UNSETTLED, 3: UNSETTLED, 4: UNSETTLED}
    assert odds.bye == {1: 1.0 - UNSETTLED, 2: UNSETTLED, 3: UNSETTLED, 4: UNSETTLED}


def test_a_tied_game_gives_each_team_half_a_win() -> None:
    records = {1: Record(7, 6, 0, 1300.0), 2: Record(6, 7, 0, 1400.0), 3: Record(7, 6, 0, 1200.0)}
    scores = {1: Score(100.0, 0.0), 2: Score(100.0, 0.0), 3: Score(0.0, 0.0)}

    # 7.5 wins for team 1 against 6.5 for team 2, and team 3 has 7 whatever happens.
    odds = race_odds(records, [week([(1, 2)], scores)], 1, runs=RUNS)

    assert odds.made[1] == 1.0 - UNSETTLED


def test_the_same_standings_give_the_same_chances() -> None:
    records = {1: Record(7, 6, 0, 1300.0), 2: Record(7, 6, 0, 1300.0), 3: Record(7, 6, 0, 1300.0)}
    weeks = [week([(1, 2)], even(1, 2, 3)), week([(2, 3)], even(1, 2, 3), number=15)]

    assert race_odds(records, weeks, 1, runs=RUNS) == race_odds(records, weeks, 1, runs=RUNS)


def test_each_run_s_seeding_is_counted() -> None:
    records = {1: Record(9, 4, 0, 1400.0), 2: Record(7, 6, 0, 1300.0), 3: Record(7, 6, 0, 1300.0)}
    scores = {1: Score(100.0, 0.0), 2: Score(90.0, 0.0), 3: Score(110.0, 0.0)}

    odds = race_odds(records, [week([(2, 3)], scores)], 2, runs=RUNS)

    assert odds.seedings == {(1, 3): 1.0}


def bracket(*matches: dict[str, Any]) -> list[BracketMatch]:
    return [BracketMatch.model_validate(match) for match in matches]


# Six made-up teams seeded 11 to 16, as Sleeper lays out six: the third seed plays the sixth
# and the fourth the fifth, and the two best wait for the winners.
SIX = bracket(
    {"r": 1, "m": 1, "t1": 14, "t2": 15},
    {"r": 1, "m": 2, "t1": 16, "t2": 13},
    {"r": 2, "m": 3, "t1": 11, "t2_from": {"w": 1}},
    {"r": 2, "m": 4, "t1": 12, "t2_from": {"w": 2}},
    {"r": 2, "m": 5, "t1_from": {"l": 1}, "t2_from": {"l": 2}},
    {"r": 3, "m": 6, "t1_from": {"w": 3}, "t2_from": {"w": 4}},
)
SIX_ORDER = [11, 12, 13, 14, 15, 16]


def test_a_bracket_seeded_in_order_pairs_its_teams_as_the_seeds_say() -> None:
    assert seeded_in_order(SIX, SIX_ORDER)
    # The first and second seeds the other way round wait for the wrong winners.
    assert not seeded_in_order(SIX, [12, 11, 13, 14, 15, 16])
    # The third and fourth seeds the other way round pair up wrongly in the first round.
    assert not seeded_in_order(SIX, [11, 12, 14, 13, 15, 16])
    # A match for a lower place, with one team set and the other a loser, is no bye.
    lower = bracket({"r": 2, "m": 7, "t1": 16, "t2_from": {"l": 1}})
    assert seeded_in_order([*SIX, *lower], SIX_ORDER)


def test_reseeding_puts_each_team_in_its_seed_s_place() -> None:
    path = title_path(SIX)
    slots = {team: SIX_ORDER.index(team) for team in SIX_ORDER}

    moved = reseed(path, slots, [21, 22, 23, 24, 25, 26])

    assert [(match.number, match.team1, match.team2) for match in moved] == [
        (1, 24, 25),
        (2, 26, 23),
        (3, 21, None),
        (4, 22, None),
        (6, None, None),
    ]


def better(weeks: tuple[int, ...], first: int, second: int) -> float:
    """The lower roster id wins three times in four."""
    del weeks
    return 0.75 if first < second else 0.25


WEEKS = {1: (15,), 2: (16,), 3: (17,)}


def test_one_sure_seeding_gives_the_title_chance_through_its_bracket() -> None:
    path = title_path(SIX)
    slots = {team: SIX_ORDER.index(team) for team in SIX_ORDER}
    odds = RaceOdds(dict.fromkeys(SIX_ORDER, 1.0), {}, {tuple(SIX_ORDER): 1.0})

    seeded = seeded_title(path, slots, odds, WEEKS, better)

    exact = title_odds(path, WEEKS, better)
    assert seeded.title == pytest.approx({team: exact.title(team) for team in SIX_ORDER})
    assert seeded.final == pytest.approx({team: exact.reach_final(team) for team in SIX_ORDER})
    assert seeded.contenders() == exact.contenders()


def test_the_title_chance_weighs_each_seeding_by_how_often_it_comes() -> None:
    path = title_path(SIX)
    slots = {team: SIX_ORDER.index(team) for team in SIX_ORDER}
    # Team 17 takes the sixth place in a quarter of the runs; team 18 never makes it.
    other = (11, 12, 13, 14, 15, 17)
    made = dict.fromkeys(SIX_ORDER, 1.0) | {16: 0.75, 17: 0.25, 18: 0.0}
    odds = RaceOdds(made, {}, {tuple(SIX_ORDER): 0.75, other: 0.25})

    seeded = seeded_title(path, slots, odds, WEEKS, better)

    alone = title_odds(path, WEEKS, better)
    swapped = title_odds(reseed(path, slots, other), WEEKS, better)
    assert seeded.title[11] == pytest.approx(0.75 * alone.title(11) + 0.25 * swapped.title(11))
    assert seeded.title[17] == pytest.approx(0.25 * swapped.title(17))
    assert seeded.title[18] == 0.0
    assert 18 not in seeded.contenders()
    assert sum(seeded.title.values()) == pytest.approx(1.0)
    assert sum(seeded.final.values()) == pytest.approx(2.0)


def test_a_team_no_run_seeds_still_has_a_chance_while_its_wins_allow_one() -> None:
    path = title_path(SIX)
    slots = {team: SIX_ORDER.index(team) for team in SIX_ORDER}
    made = dict.fromkeys(SIX_ORDER, 1.0) | {17: UNSETTLED}
    odds = RaceOdds(made, {}, {tuple(SIX_ORDER): 1.0})

    seeded = seeded_title(path, slots, odds, WEEKS, better)

    assert (seeded.title[17], seeded.final[17]) == (UNSETTLED, UNSETTLED)
