"""The review's wording, on made-up weeks."""

import pytest

from sports_tools.review.lineups import Calls, Scored, Swap, summarize
from sports_tools.review.report import (
    best_line,
    breakdown,
    calls_line,
    describe,
    describe_swap,
    record_line,
    result,
    summary_lines,
    title,
    tool_line,
    week_lines,
    weeks_line,
)
from sports_tools.review.season import SeasonReview
from tests.review.builders import swap, week


def test_the_title_names_the_weeks_looked_at() -> None:
    season = SeasonReview(2026, list(range(1, 15)), "baseline", [])
    one_week = SeasonReview(2026, [13], "baseline", [])

    assert title(season) == "Review of the lineups you set in weeks 1 to 14 of 2026"
    assert title(one_week) == "Review of the lineups you set in week 13 of 2026"


def test_a_player_is_described_with_his_position_and_his_points() -> None:
    assert describe(Scored("103", "Wade Receiver", "WR", 12.5)) == "Wade Receiver (WR, 12.50)"
    assert describe(Scored("103", "Wade Receiver", "WR", 12.5), points=False) == (
        "Wade Receiver (WR)"
    )
    assert describe(Scored("999", "Unknown player 999", None, 3.0)) == ("Unknown player 999 (3.00)")
    assert describe(Scored("999", "Unknown player 999", None, 3.0), points=False) == (
        "Unknown player 999"
    )


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            swap(12.5, 4.0),
            "Wade Receiver (WR, 12.50) at FLEX in place of Rush Carrier (RB, 4.00): +8.50",
        ),
        (
            swap(3.0, 15.0, confidence=0.84),
            "Wade Receiver (WR, 3.00) at FLEX in place of Rush Carrier (RB, 15.00): -12.00. "
            "It stated 84%.",
        ),
        (
            swap(9.0, 8.0, confidence=0.53),
            "Wade Receiver (WR, 9.00) at FLEX in place of Rush Carrier (RB, 8.00): +1.00. "
            "It stated 53%, a coin flip.",
        ),
        (
            swap(6.0, 0.0, absent=True),
            "Wade Receiver (WR, 6.00) at FLEX in place of Rush Carrier (RB), who did not play: "
            "+6.00",
        ),
        (
            swap(6.0, 0.0, bye=True),
            "Wade Receiver (WR, 6.00) at FLEX in place of Rush Carrier (RB), who was on a bye: "
            "+6.00",
        ),
        (swap(6.0, None), "Wade Receiver (WR, 6.00) at FLEX, which you left empty: +6.00"),
        (swap(None, -2.0, "RB"), "Nobody at RB in place of Rush Carrier (RB, -2.00): +2.00"),
    ],
)
def test_a_swap_is_described_with_the_points_it_would_have_added(
    change: Swap, expected: str
) -> None:
    assert describe_swap(change) == expected


def test_how_a_week_s_game_ended() -> None:
    assert result(week(1, score=117.2, opponent_score=101.0)) == "Won 117.20 to 101.00"
    assert result(week(1, score=95.0, opponent_score=101.5)) == "Lost 95.00 to 101.50"
    assert result(week(1, score=100.0, opponent_score=100.0)) == "Tied 100.00 to 100.00"
    assert result(week(1)) == ""


def test_the_weeks_reviewed() -> None:
    assert weeks_line((week(7),)) == "1 week reviewed: week 7."
    assert weeks_line((week(1), week(2), week(13))) == ("3 weeks reviewed, from week 1 to week 13.")


def test_the_owner_s_lineups_against_the_best() -> None:
    season = summarize([week(1), week(2, points=1050.5, best_points=1100.0)])

    assert best_line(season) == (
        "Your lineups scored 1,150.50 points. The best lineup there was each week comes to "
        "1,210.00, so 59.50 points stayed on your bench, 29.75 a week: you got 95% of what "
        "was there."
    )


def test_one_week_has_no_figure_for_each_week() -> None:
    assert best_line(summarize([week(1)])) == (
        "Your lineups scored 100.00 points. The best lineup there was each week comes to "
        "110.00, so 10.00 points stayed on your bench: you got 91% of what was there."
    )


def test_nothing_left_on_the_bench() -> None:
    assert best_line(summarize([week(1, best_points=100.0)])) == (
        "Your lineups scored 100.00 points, and no lineup you could have set would have "
        "scored more."
    )


def test_a_share_of_nothing_is_still_a_share() -> None:
    scoreless = summarize([week(1, points=0.0, tool_points=5.0)])

    assert best_line(scoreless).endswith(
        "so 110.00 points stayed on your bench: you got 0% of what was there."
    )
    assert tool_line(scoreless, 1) == (
        "The tool's lineups would have scored 5.00, which is 5.00 more than yours, and 5% of "
        "what was there. That difference is made of:"
    )


def test_a_season_without_points_to_take_a_share_of() -> None:
    # A lineup that lost points, when an empty one would have scored none.
    assert best_line(summarize([week(1, points=-2.0, best_points=0.0)])) == (
        "Your lineups scored -2.00 points. The best lineup there was each week comes to 0.00, "
        "so 2.00 points stayed on your bench."
    )


def test_the_tool_s_lineups_against_the_owner_s() -> None:
    ahead = summarize([week(1, tool_points=104.0), week(2, tool_points=101.0)])
    behind = summarize([week(1, tool_points=97.5)])
    level = summarize([week(1)])
    nothing = summarize([week(1, points=0.0, best_points=0.0, tool_points=0.0)])

    assert tool_line(ahead, 2) == (
        "The tool's lineups would have scored 205.00, which is 5.00 more than yours, 2.50 a "
        "week, and 93% of what was there. That difference is made of:"
    )
    assert tool_line(behind, 1) == (
        "The tool's lineups would have scored 97.50, which is 2.50 fewer than yours, and 89% "
        "of what was there. That difference is made of:"
    )
    # Two swaps can cancel out.
    assert tool_line(level, 2) == (
        "The tool's lineups would have scored 100.00, the same as yours, and 91% of what was "
        "there. Its changes cancel out:"
    )
    assert tool_line(level, 0) == (
        "The tool's lineups would have scored 100.00, the same as yours: it would have "
        "started the same players."
    )
    assert tool_line(nothing, 1) == (
        "The tool's lineups would have scored 0.00, the same as yours. Its changes cancel out:"
    )


def test_the_calls_between_two_players_who_both_played() -> None:
    assert calls_line(Calls(21, 6.3, 12, 8, 0.58, 9)) == (
        "+6.30 from 21 calls between two players who both played. The tool's pick outscored "
        "yours 12 times, and yours outscored its pick 8 times, with 1 level. It stated 58% "
        "on average for its picks, and 9 of the calls were coin flips by its own measure."
    )
    assert calls_line(Calls(1, -12.0, 0, 1, 0.84, 0)) == (
        "-12.00 from 1 call between two players who both played. The tool's pick outscored "
        "yours 0 times, and yours outscored its pick 1 time. It stated 84% on average for "
        "its picks."
    )
    assert calls_line(Calls(2, 1.5, 1, 1, 0.55, 1)).endswith(
        "It stated 55% on average for its picks, and 1 of the calls was a coin flip by its "
        "own measure."
    )
    # A call with a player who had no projection has no stated chance.
    assert calls_line(Calls(1, 2.0, 1, 0, None, 0)).endswith(
        "The tool's pick outscored yours 1 time, and yours outscored its pick 0 times."
    )


def test_the_difference_is_broken_down_by_kind() -> None:
    season = summarize(
        [
            week(
                1,
                tool_points=122.0,
                tool_swaps=(
                    swap(10.0, 4.0, confidence=0.7),
                    swap(7.0, 0.0, bye=True),
                    swap(12.0, 0.0, absent=True),
                    swap(4.0, None),
                ),
            )
        ]
    )

    calls, byes, absent, empty = breakdown(season)

    assert calls.startswith("+6.00 from 1 call between two players who both played.")
    assert byes == (
        "+7.00 from replacing 1 starter of yours who was on a bye. The schedule says so "
        "before the week, and the tool never starts a player on a bye."
    )
    assert absent == (
        "+12.00 from replacing 1 starter of yours who did not play. The replay only knows "
        "that afterwards, where the tool sits a player once Sleeper lists him as out."
    )
    assert empty == "+4.00 from filling 1 slot you left empty."
    assert breakdown(summarize([week(1)])) == []


def test_several_starters_on_a_bye_or_absent_and_several_empty_slots() -> None:
    season = summarize(
        [
            week(
                1,
                tool_swaps=(
                    swap(7.0, 0.0, bye=True),
                    swap(2.5, 0.0, "WR", bye=True),
                    swap(12.0, 0.0, absent=True),
                    swap(3.0, 0.0, "RB", absent=True),
                    swap(4.0, None),
                    swap(1.5, None, "WR"),
                ),
            )
        ]
    )

    byes, absent, empty = breakdown(season)

    assert byes.startswith("+9.50 from replacing 2 starters of yours who were on a bye.")
    assert absent.startswith("+15.00 from replacing 2 starters of yours who did not play.")
    assert empty == "+5.50 from filling 2 slots you left empty."


def test_the_record_as_played_and_with_the_other_lineups() -> None:
    season = summarize(
        [
            week(1, tool_points=106.0, score=100.0, opponent_score=104.0),
            week(2, score=100.0, opponent_score=120.0),
            week(3, score=100.0, opponent_score=90.0),
        ]
    )

    assert record_line(season) == (
        "Record: 1-2 as played. With the tool's lineups against the same opponents' scores: "
        "2-1. With the best lineups: 2-1."
    )
    assert record_line(summarize([week(1)])) is None


def test_a_season_in_a_few_sentences() -> None:
    weeks = (
        week(
            1,
            tool_points=106.0,
            tool_swaps=(swap(10.0, 4.0, confidence=0.7),),
            score=100.0,
            opponent_score=104.0,
        ),
        week(2),
    )

    lines = summary_lines(weeks)

    assert lines[0] == "2 weeks reviewed, from week 1 to week 2."
    assert lines[1].startswith("Your lineups scored 200.00 points.")
    assert lines[2].startswith("The tool's lineups would have scored 206.00, which is 6.00 more")
    # The breakdown is indented under the sentence it explains.
    assert lines[3].startswith("  +6.00 from 1 call between two players who both played.")
    assert lines[4].startswith("Record: 0-1 as played.")
    assert len(lines) == 5
    # Without an opponent there is no record to give.
    assert len(summary_lines((week(1),))) == 3


def test_a_week_s_differences() -> None:
    call = swap(10.0, 4.0, confidence=0.7)
    hindsight = swap(14.0, 4.0)

    assert week_lines(week(3)) == [
        "Week 3: you set the best lineup there was, and the tool would have set the same one."
    ]
    assert week_lines(week(3, tool_swaps=(call,), best_swaps=(hindsight,))) == [
        "Week 3",
        "  The tool would have started",
        f"    {describe_swap(call)}",
        "  The best lineup started",
        f"    {describe_swap(hindsight)}",
    ]
    assert week_lines(week(3, best_swaps=(hindsight,))) == [
        "Week 3",
        "  The tool would have started the same players.",
        "  The best lineup started",
        f"    {describe_swap(hindsight)}",
    ]
    assert week_lines(week(3, tool_swaps=(call,))) == [
        "Week 3",
        "  The tool would have started",
        f"    {describe_swap(call)}",
        "  You set the best lineup there was.",
    ]
