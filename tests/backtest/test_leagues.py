import math
import random

import pytest

from sports_tools.backtest.leagues import (
    DEFAULT_SLOTS,
    deal,
    grade,
    playable_slots,
    roster_counts,
    team_calls,
)
from sports_tools.backtest.models import WeekReplay
from sports_tools.lineup.confidence import chance_to_outscore
from sports_tools.sleeper.models import RosterSlots
from tests.backtest.builders import graded


def shuffler(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311 - a repeatable shuffle, not a secret


def test_playable_slots_leave_out_what_the_projections_do_not_cover() -> None:
    slots = RosterSlots(("QB", "RB", "FLEX", "K", "DEF", "IDP_FLEX", "DL"), bench=5)

    assert playable_slots(slots) == ("QB", "RB", "FLEX", "K")


@pytest.mark.parametrize(
    ("starting", "bench", "expected"),
    [
        # A slot each, a running back for the flex, and the bench in turn.
        (DEFAULT_SLOTS.starting, 6, {"QB": 2, "RB": 5, "WR": 4, "TE": 2, "K": 1}),
        # A superflex adds a quarterback, and two flexes add a back and a receiver.
        (
            ("QB", "RB", "WR", "TE", "FLEX", "FLEX", "SUPER_FLEX"),
            2,
            {"QB": 2, "RB": 3, "WR": 3, "TE": 1},
        ),
        # A flex for receivers and tight ends adds a receiver.
        (("WR", "REC_FLEX"), 0, {"WR": 2}),
        # A league without backs or receivers puts its flex and its bench elsewhere.
        (("QB", "TE", "SUPER_FLEX"), 3, {"QB": 4, "TE": 2}),
        # A bench with nobody to put on it stays empty.
        (("K",), 4, {"K": 1}),
        (("DEF",), 4, {}),
    ],
)
def test_roster_counts(starting: tuple[str, ...], bench: int, expected: dict[str, int]) -> None:
    assert roster_counts(RosterSlots(starting, bench)) == expected


def test_a_flex_for_tight_ends_alone_adds_one() -> None:
    # No league slot takes only these, so the eligibility is given directly.
    from sports_tools.backtest.leagues import _flex_position

    assert _flex_position(frozenset({"TE", "K"}), {"TE": 0, "K": 0}) == "TE"


def test_deal_shares_the_best_projected_players_at_each_position() -> None:
    slots = RosterSlots(("QB", "RB"), bench=1)
    quarterbacks = [graded(f"qb{n}", "QB", projected=20.0 - n) for n in range(5)]
    backs = [graded(f"rb{n}", "RB", projected=15.0 - n) for n in range(5)]
    receivers = [graded("wr0", "WR", projected=30.0)]

    rosters = deal([*quarterbacks, *backs, *receivers], slots, 2, shuffler(3))

    # Each team holds one quarterback and two backs, and no position the league has no use for.
    assert [sorted(player.position for player in roster) for roster in rosters] == [
        ["QB", "RB", "RB"],
        ["QB", "RB", "RB"],
    ]
    dealt = {player.player_id for roster in rosters for player in roster}
    assert dealt == {"qb0", "qb1", "rb0", "rb1", "rb2", "rb3"}


def test_deal_is_settled_by_the_random_numbers() -> None:
    slots = RosterSlots(("RB",), bench=0)
    backs = [graded(f"rb{n}", projected=15.0) for n in range(8)]

    first = deal(backs, slots, 8, shuffler(1))
    again = deal(backs, slots, 8, shuffler(1))
    other = deal(backs, slots, 8, shuffler(2))

    assert first == again
    assert first != other
    # Players projected alike are ranked by id before they are shuffled.
    assert deal(backs[::-1], slots, 8, shuffler(1)) == first


def test_deal_with_too_few_players_leaves_teams_short() -> None:
    slots = RosterSlots(("RB", "RB"), bench=0)

    rosters = deal([graded("rb0"), graded("rb1"), graded("rb2")], slots, 2, shuffler(1))

    assert sorted(len(roster) for roster in rosters) == [1, 2]


def test_a_call_is_graded_against_what_the_two_players_scored() -> None:
    slots = RosterSlots(("QB", "RB", "FLEX"), bench=2)
    roster = [
        graded("qb", "QB", projected=18.0, actual=25.0),
        graded("rb1", projected=14.0, spread=6.0, actual=3.0, team="KC", opponent="DAL"),
        graded("rb2", projected=12.0, spread=5.0, actual=9.0, team="MIA", opponent="BUF"),
        graded("wr", "WR", projected=9.0, spread=4.0, actual=11.0, team="DAL", opponent="KC"),
    ]

    calls = team_calls(roster, slots)

    # The quarterback has nobody to come in for him, so that call has no confidence.
    assert [(call.slot, call.position) for call in calls] == [("RB", "RB"), ("FLEX", "RB")]
    back, flex = calls
    assert (back.season, back.week) == (2026, 5)
    # Without the first back, the second moves up and the receiver comes in at the flex.
    assert back.gap == pytest.approx(5.0)
    assert back.spread == pytest.approx(math.hypot(6.0, 4.0))
    assert back.confidence == pytest.approx(chance_to_outscore(14.0, 6.0, 9.0, 4.0))
    assert back.outcome == 0.0  # 3 points against 11
    assert back.same_game is True
    assert flex.gap == pytest.approx(3.0)
    assert flex.confidence == pytest.approx(chance_to_outscore(12.0, 5.0, 9.0, 4.0))
    assert flex.outcome == 0.0  # 9 points against 11
    assert flex.same_game is False
    assert flex.when == (2026, 5)


@pytest.mark.parametrize(("scored", "outcome"), [(12.0, 1.0), (8.0, 0.5), (2.0, 0.0)])
def test_a_tie_counts_as_half_right(scored: float, outcome: float) -> None:
    roster = [graded("rb1", projected=14.0, actual=scored), graded("rb2", actual=8.0)]

    (call,) = team_calls(roster, RosterSlots(("RB",), bench=1))

    assert call.outcome == outcome


def test_teammates_are_in_the_same_game() -> None:
    one, other = graded("rb1"), graded("rb2", opponent="DAL")
    elsewhere = graded("rb3", team="MIA", opponent="BUF")

    assert one.same_game(other)
    assert not one.same_game(elsewhere)


def week_of_backs(week: int = 5) -> WeekReplay:
    players = tuple(
        graded(f"rb{n}", projected=20.0 - n, actual=float((n * 7) % 11), week=week)
        for n in range(8)
    )
    return WeekReplay(2026, week, players)


def test_grade_deals_every_week_into_leagues_and_grades_each_team() -> None:
    slots = RosterSlots(("RB",), bench=1)

    calls = grade([week_of_backs(5), week_of_backs(6)], slots, teams=4, leagues=3)

    # One call for each of 4 teams, in each of 3 leagues, in each of 2 weeks.
    assert len(calls) == 24
    assert {call.when for call in calls} == {(2026, 5), (2026, 6)}
    assert all(call.confidence > 0.5 for call in calls)


def test_the_seed_settles_the_leagues_whatever_else_is_replayed() -> None:
    slots = RosterSlots(("RB",), bench=1)
    alone = grade([week_of_backs(6)], slots, teams=4, leagues=2, seed=9)
    together = grade([week_of_backs(5), week_of_backs(6)], slots, teams=4, leagues=2, seed=9)

    assert together[-len(alone) :] == alone
    assert grade([week_of_backs(6)], slots, teams=4, leagues=2, seed=9) == alone
    assert grade([week_of_backs(6)], slots, teams=4, leagues=2, seed=10) != alone


def test_a_week_with_nobody_to_grade_gives_no_calls() -> None:
    assert grade([WeekReplay(2026, 1, ())]) == []
