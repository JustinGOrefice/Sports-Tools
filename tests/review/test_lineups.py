"""One past week's lineup, graded against the best there was and against the tool's."""

import pytest

from sports_tools.lineup.confidence import chance_to_outscore
from sports_tools.review import lineups
from sports_tools.review.lineups import (
    Calls,
    Idle,
    Record,
    Scored,
    Swap,
    official_points,
    review_week,
    summarize,
)
from tests.backtest.builders import graded
from tests.review.builders import league, people, side, swap, week

LEAGUE = league("QB", "RB", "FLEX", "BN", "BN")
PLAYERS = people(quinn="QB", rush="RB", wade="WR", tad="TE", spare="RB")

# What the tool would have projected: Tad a little ahead of Wade, and Rush ahead of Spare.
PROJECTED = {
    "quinn": graded("quinn", "QB", team="KC", opponent="DAL", projected=18.0),
    "rush": graded("rush", "RB", team="MIA", opponent="BUF", projected=9.0),
    "wade": graded("wade", "WR", team="DET", opponent="GB", projected=8.0),
    "tad": graded("tad", "TE", team="SEA", opponent="NYJ", projected=10.0),
    "spare": graded("spare", "RB", team="LAR", opponent="SF", projected=6.0),
}

SCORED = {"quinn": 20.0, "rush": 5.5, "wade": 4.25, "tad": 11.0, "spare": 14.0}
STARTERS = ["quinn", "rush", "wade"]


def scored(player_id: str, points: float | None = None) -> Scored:
    position = PLAYERS[player_id].position
    return Scored(
        player_id, player_id.title(), position, SCORED[player_id] if points is None else points
    )


def test_a_week_is_graded_against_the_best_lineup_and_the_tool_s() -> None:
    week = review_week(LEAGUE, 5, side(STARTERS, SCORED), PLAYERS, PROJECTED)

    assert week.week == 5
    assert week.points == 29.75
    # With the results in hand, Spare and Tad should have started.
    assert week.best_points == 45.0
    assert week.left_on_bench == 15.25
    assert week.best_swaps == (
        Swap("RB", scored("spare"), scored("rush")),
        Swap("FLEX", scored("tad"), scored("wade")),
    )
    # The tool only knew the projections, so it keeps Rush and brings Tad in.
    assert week.tool_points == 36.5
    assert week.tool_gain == 6.75
    (swap,) = week.tool_swaps
    assert (swap.slot, swap.start, swap.sit) == ("FLEX", scored("tad"), scored("wade"))
    assert swap.confidence == pytest.approx(chance_to_outscore(10.0, 5.0, 8.0, 5.0))
    assert swap.gain == 6.75
    assert swap.is_call
    assert not swap.coin_flip
    assert not swap.absent
    # No opponent was given.
    assert week.score is None
    assert week.opponent_score is None


def test_a_week_in_which_nothing_would_have_changed() -> None:
    points = {"quinn": 20.0, "rush": 15.0, "wade": 4.0, "tad": 12.0, "spare": 3.0}

    week = review_week(LEAGUE, 5, side(["quinn", "rush", "tad"], points), PLAYERS, PROJECTED)

    assert week.points == week.best_points == week.tool_points == 47.0
    assert week.best_swaps == ()
    assert week.tool_swaps == ()
    assert week.left_on_bench == 0.0
    assert week.tool_gain == 0.0


def test_the_tool_s_pick_can_score_fewer_points_than_the_owner_s() -> None:
    points = SCORED | {"wade": 16.0}

    week = review_week(LEAGUE, 5, side(STARTERS, points), PLAYERS, PROJECTED)

    (swap,) = week.tool_swaps
    assert swap.gain == -5.0
    assert week.tool_gain == -5.0
    assert week.tool_points < week.points <= week.best_points


def test_a_close_call_is_a_coin_flip() -> None:
    projected = PROJECTED | {"tad": graded("tad", "TE", team="SEA", projected=8.5)}

    week = review_week(LEAGUE, 5, side(STARTERS, SCORED), PLAYERS, projected)

    (swap,) = week.tool_swaps
    assert swap.confidence == pytest.approx(chance_to_outscore(8.5, 5.0, 8.0, 5.0))
    assert swap.coin_flip


def test_two_players_in_the_same_game_are_linked_by_the_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(lineups, "SAME_GAME_LINK", 0.5)
    projected = PROJECTED | {"tad": graded("tad", "TE", team="GB", opponent="DET", projected=10.0)}

    week = review_week(LEAGUE, 5, side(STARTERS, SCORED), PLAYERS, projected)

    (swap,) = week.tool_swaps
    assert swap.confidence == pytest.approx(chance_to_outscore(10.0, 5.0, 8.0, 5.0, 0.5))
    assert swap.confidence > chance_to_outscore(10.0, 5.0, 8.0, 5.0)


def test_a_starter_with_no_statistics_is_sat_and_counted_apart() -> None:
    points = SCORED | {"rush": 0.0}
    projected = {key: player for key, player in PROJECTED.items() if key != "rush"}

    week = review_week(
        LEAGUE, 5, side(STARTERS, points), PLAYERS, projected, idle=Idle(absent={"rush"})
    )

    absent, call = week.tool_swaps
    assert (absent.slot, absent.start, absent.sit) == ("RB", scored("spare"), scored("rush", 0.0))
    assert absent.absent
    assert not absent.is_call
    # There is no stated chance against a player who did not play.
    assert absent.confidence is None
    assert absent.gain == 14.0
    assert call.is_call
    assert week.tool_points == 45.0
    # The best lineup makes the same swap, and it says he did not play as well.
    assert week.best_swaps[0] == Swap("RB", scored("spare"), scored("rush", 0.0), absent=True)


def test_an_absent_starter_nobody_can_replace_is_not_a_swap() -> None:
    lone = league("QB", "RB", "BN")
    points = {"quinn": 20.0, "rush": 0.0, "wade": 9.0}

    week = review_week(
        lone,
        5,
        side(["quinn", "rush"], points),
        PLAYERS,
        {"quinn": PROJECTED["quinn"], "wade": PROJECTED["wade"]},
        idle=Idle(absent={"rush"}),
    )

    assert week.tool_swaps == ()
    assert week.tool_points == week.points == 20.0


def test_an_absent_player_on_the_bench_is_not_started() -> None:
    projected = {key: player for key, player in PROJECTED.items() if key != "tad"}

    week = review_week(
        LEAGUE,
        5,
        side(STARTERS, SCORED | {"tad": 0.0}),
        PLAYERS,
        projected,
        idle=Idle(absent={"tad"}),
    )

    assert week.tool_swaps == ()


def test_a_starter_on_a_bye_is_sat_and_counted_on_his_own() -> None:
    points = SCORED | {"rush": 0.0}
    projected = {key: player for key, player in PROJECTED.items() if key != "rush"}

    week = review_week(
        LEAGUE, 7, side(STARTERS, points), PLAYERS, projected, idle=Idle(byes={"rush"})
    )

    bye, call = week.tool_swaps
    assert (bye.slot, bye.start, bye.sit) == ("RB", scored("spare"), scored("rush", 0.0))
    assert bye.bye
    # The schedule said so beforehand, so it is neither hindsight nor a call.
    assert not bye.absent
    assert not bye.is_call
    assert bye.confidence is None
    assert bye.gain == 14.0
    assert call.is_call
    assert week.tool_points == 45.0
    assert week.best_swaps[0] == Swap("RB", scored("spare"), scored("rush", 0.0), bye=True)


def test_a_starter_on_a_bye_nobody_can_replace_is_not_a_swap() -> None:
    lone = league("QB", "RB", "BN")
    points = {"quinn": 20.0, "rush": 0.0, "wade": 9.0}

    week = review_week(
        lone,
        7,
        side(["quinn", "rush"], points),
        PLAYERS,
        {"quinn": PROJECTED["quinn"], "wade": PROJECTED["wade"]},
        idle=Idle(byes={"rush"}),
    )

    assert week.tool_swaps == ()


def test_a_player_on_a_bye_is_not_brought_in_from_the_bench() -> None:
    projected = {key: player for key, player in PROJECTED.items() if key != "tad"}

    week = review_week(
        LEAGUE,
        7,
        side(STARTERS, SCORED | {"tad": 0.0}),
        PLAYERS,
        projected,
        idle=Idle(byes={"tad"}),
    )

    assert week.tool_swaps == ()


def test_a_slot_left_empty_is_filled() -> None:
    week = review_week(LEAGUE, 5, side(["quinn", "0", "wade"], SCORED), PLAYERS, PROJECTED)

    assert week.points == 24.25
    rb, flex = week.tool_swaps
    assert (rb.slot, rb.start, rb.sit) == ("RB", scored("rush"), None)
    assert rb.fills_empty_slot
    assert not rb.is_call
    assert rb.confidence is None
    assert rb.gain == 5.5
    assert flex.is_call
    assert week.tool_points == 36.5


def test_a_starter_without_a_projection_is_left_where_he_is() -> None:
    defence = league("QB", "DEF", "BN")
    players = people(quinn="QB", lions="DEF", bears="DEF")
    points = {"quinn": 20.0, "lions": 2.0, "bears": 15.0}

    week = review_week(
        defence, 5, side(["quinn", "lions"], points), players, {"quinn": PROJECTED["quinn"]}
    )

    # Nothing is projected for a defence, so the tool has no opinion. Hindsight does.
    assert week.tool_swaps == ()
    assert week.tool_points == 22.0
    assert week.best_points == 35.0
    (swap,) = week.best_swaps
    assert (swap.slot, swap.start.name if swap.start else None, swap.gain) == (
        "DEF",
        "Bears",
        13.0,
    )


def test_a_defence_on_a_bye_gives_way_to_the_one_on_the_bench() -> None:
    defence = league("QB", "DEF", "BN")
    players = people(quinn="QB", lions="DEF", bears="DEF")
    points = {"quinn": 20.0, "lions": 0.0, "bears": 9.0}

    week = review_week(
        defence,
        7,
        side(["quinn", "lions"], points),
        players,
        {"quinn": PROJECTED["quinn"]},
        idle=Idle(byes={"lions"}),
    )

    # Nothing is projected for either defence, but the schedule says one of them is off.
    expected = Swap(
        "DEF", Scored("bears", "Bears", "DEF", 9.0), Scored("lions", "Lions", "DEF", 0.0), bye=True
    )
    assert week.tool_swaps == (expected,)
    assert week.best_swaps == (expected,)
    assert week.tool_points == week.best_points == 29.0


def test_a_bench_player_without_a_projection_fills_an_empty_slot() -> None:
    defence = league("QB", "DEF", "BN")
    players = people(quinn="QB", lions="DEF")
    points = {"quinn": 20.0, "lions": 7.0}

    week = review_week(
        defence, 5, side(["quinn", "0"], points), players, {"quinn": PROJECTED["quinn"]}
    )

    (swap,) = week.tool_swaps
    assert swap.fills_empty_slot
    assert swap.start == Scored("lions", "Lions", "DEF", 7.0)
    assert week.tool_points == 27.0


def test_a_call_for_a_player_without_a_projection_has_no_stated_chance() -> None:
    lone = league("QB", "RB", "BN")
    players = people(quinn="QB", rush="RB", rookie="RB")
    points = {"quinn": 20.0, "rush": 1.0, "rookie": 8.0}
    # A starter projected to lose points gives way to a player there is nothing to go on for.
    projected = {
        "quinn": PROJECTED["quinn"],
        "rush": graded("rush", "RB", team="MIA", projected=-0.5),
    }

    week = review_week(lone, 5, side(["quinn", "rush"], points), players, projected)

    (swap,) = week.tool_swaps
    assert swap.start == Scored("rookie", "Rookie", "RB", 8.0)
    assert swap.is_call
    assert swap.confidence is None
    assert not swap.coin_flip


def test_a_player_coming_in_can_take_the_slot_of_a_starter_who_moves() -> None:
    backs = league("RB", "FLEX", "BN")
    players = people(first="RB", second="RB", wide="WR")
    points = {"first": 2.0, "second": 9.0, "wide": 12.0}
    projected = {
        "first": graded("first", "RB", team="KC", projected=4.0),
        "second": graded("second", "RB", team="MIA", projected=9.0),
        "wide": graded("wide", "WR", team="DET", projected=11.0),
    }

    week = review_week(backs, 5, side(["first", "second"], points), players, projected)

    # The receiver only fits FLEX, so the second back moves to RB and the first goes out.
    (swap,) = week.tool_swaps
    assert swap.slot == "FLEX"
    assert swap.start == Scored("wide", "Wide", "WR", 12.0)
    assert swap.sit == Scored("first", "First", "RB", 2.0)
    assert week.tool_points == 21.0


def test_the_best_lineup_leaves_a_slot_empty_rather_than_lose_points() -> None:
    lone = league("QB", "RB")
    points = {"quinn": 20.0, "rush": -2.0}

    week = review_week(lone, 5, side(["quinn", "rush"], points), PLAYERS, PROJECTED)

    assert week.points == 18.0
    assert week.best_points == 20.0
    assert week.best_swaps == (Swap("RB", None, scored("rush", -2.0)),)
    assert week.best_swaps[0].gain == 2.0


def test_a_player_sleeper_no_longer_lists_keeps_his_projected_position() -> None:
    players = people(quinn="QB", rush="RB", wade="WR")
    points = {"quinn": 20.0, "rush": 5.0, "wade": 4.0, "999": 12.0}
    projected = PROJECTED | {"999": graded("999", "WR", team="SEA", projected=11.0)}

    week = review_week(LEAGUE, 5, side(STARTERS, points), players, projected)

    (swap,) = week.tool_swaps
    assert swap.start == Scored("999", "Unknown player 999", None, 12.0)
    assert swap.slot == "FLEX"


def test_a_player_missing_from_the_week_s_points_scored_nothing() -> None:
    matchup = side(STARTERS, SCORED, players_points={"quinn": 20.0})

    week = review_week(LEAGUE, 5, matchup, PLAYERS, {})

    assert week.points == 20.0


def test_a_week_with_an_opponent_carries_both_scores() -> None:
    mine = side(STARTERS, SCORED)
    rival = side([], {}, roster_id=2, points=31.5)

    week = review_week(LEAGUE, 5, mine, PLAYERS, PROJECTED, opponent=rival)

    assert (week.score, week.opponent_score) == (29.75, 31.5)


def test_a_commissioner_s_correction_is_the_official_score() -> None:
    assert official_points(side(STARTERS, SCORED, custom_points=40.0)) == 40.0
    assert official_points(side(STARTERS, SCORED)) == 29.75
    assert official_points(side(STARTERS, SCORED, points=None)) == 0.0


def test_a_record_shows_ties_only_when_there_are_some() -> None:
    assert str(Record(8, 5)) == "8-5"
    assert str(Record(8, 5, 1)) == "8-5-1"


def test_a_season_is_added_up() -> None:
    weeks = [
        week(
            1,
            tool_points=106.0,
            tool_swaps=(swap(10.0, 4.0, confidence=0.7),),
            score=100.0,
            opponent_score=104.0,
        ),
        week(
            2,
            points=90.0,
            best_points=120.0,
            tool_points=108.0,
            tool_swaps=(
                swap(3.0, 8.0, confidence=0.52),
                swap(6.0, 6.0, confidence=0.6),
                swap(12.0, 0.0, absent=True),
                swap(7.0, 0.0, bye=True),
                swap(4.0, None),
            ),
            score=95.0,
            opponent_score=95.0,
        ),
        # A week without an opponent counts in the points and not in the record.
        week(3, best_points=100.0),
    ]

    summary = summarize(weeks)

    assert summary.weeks == 3
    assert (summary.points, summary.best_points, summary.tool_points) == (290.0, 330.0, 314.0)
    assert summary.left_on_bench == 40.0
    assert summary.tool_gain == 24.0
    assert summary.share == pytest.approx(290 / 330)
    assert summary.tool_share == pytest.approx(314 / 330)
    assert summary.calls == Calls(
        count=3,
        points=1.0,
        tool_ahead=1,
        owner_ahead=1,
        stated=pytest.approx((0.7 + 0.52 + 0.6) / 3),
        coin_flips=1,
    )
    assert summary.calls.level == 1
    assert (summary.absent, summary.absent_points) == (1, 12.0)
    assert (summary.byes, summary.bye_points) == (1, 7.0)
    assert (summary.empty, summary.empty_points) == (1, 4.0)
    # As played: a loss and a tie. The tool's lineups win both, and so do the best.
    assert summary.record == Record(0, 1, 1)
    assert summary.tool_record == Record(2, 0, 0)
    assert summary.best_record == Record(2, 0, 0)


def test_a_corrected_score_counts_in_every_record_alike() -> None:
    # Sleeper's sum for the lineup is 47, the commissioner corrected it to 52, and the
    # opponent scored 50. Nothing would have changed, so every record is the same win.
    points = {"quinn": 20.0, "rush": 15.0, "wade": 4.0, "tad": 12.0, "spare": 3.0}
    mine = side(["quinn", "rush", "tad"], points, custom_points=52.0)
    rival = side([], {}, roster_id=2, points=50.0)

    reviewed = review_week(LEAGUE, 5, mine, PLAYERS, PROJECTED, opponent=rival)
    summary = summarize([reviewed])

    assert (reviewed.points, reviewed.score) == (47.0, 52.0)
    assert reviewed.tool_swaps == reviewed.best_swaps == ()
    assert summary.record == summary.tool_record == summary.best_record == Record(1, 0, 0)


def test_the_other_records_add_each_lineup_s_gain_to_the_official_score() -> None:
    # Corrected down from 95 to 90, against 92: a loss as played. The tool's lineup adds
    # 1 point, which still loses. The best lineup adds 4, which wins.
    corrected = week(
        1, points=95.0, tool_points=96.0, best_points=99.0, score=90.0, opponent_score=92.0
    )

    summary = summarize([corrected])

    assert summary.record == Record(0, 1, 0)
    assert summary.tool_record == Record(0, 1, 0)
    assert summary.best_record == Record(1, 0, 0)


def test_a_season_without_an_opponent_has_no_record() -> None:
    summary = summarize([week(1), week(2)])

    assert summary.record is None
    assert summary.tool_record is None
    assert summary.best_record is None
    assert summary.calls == Calls(0, 0.0, 0, 0, None, 0)


def test_a_season_in_which_nobody_scored_has_no_share() -> None:
    summary = summarize([week(1, points=0.0, best_points=0.0, tool_points=0.0)])

    assert summary.share is None
    assert summary.tool_share is None


def test_a_call_without_a_stated_chance_is_counted_and_left_out_of_the_average() -> None:
    summary = summarize([week(1, tool_swaps=(swap(9.0, 4.0), swap(2.0, 3.0, confidence=0.6)))])

    assert summary.calls.count == 2
    assert summary.calls.stated == pytest.approx(0.6)
