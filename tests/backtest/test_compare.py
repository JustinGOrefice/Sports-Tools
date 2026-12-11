import math
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from sports_tools.backtest.compare import (
    Comparison,
    Difference,
    LineupComparison,
    Outcome,
    PairedPlayer,
    PositionComparison,
    SourceScore,
    build_comparison,
    compare_accuracy,
    compare_lineups,
    fitted_note,
    outcome,
    pair,
    render_text,
    verdict,
)
from sports_tools.backtest.models import WeekReplay
from sports_tools.backtest.report import Setup
from sports_tools.sleeper.models import RosterSlots
from tests.backtest.builders import graded

# Every player and score here is made up.
GENERATED = datetime(2026, 12, 10, 23, 30, tzinfo=UTC)
SETUP = Setup(
    seasons=[2026],
    scoring="standard, with 0.5 points for each reception",
    slots=RosterSlots(("RB",), bench=1),
    teams=1,
    leagues=1,
    seed=1,
)


def paired(
    player_id: str, first: float, second: float, actual: float, **fields: Any
) -> PairedPlayer:
    values: dict[str, Any] = {"season": 2026, "week": 5, "position": "RB"} | fields
    return PairedPlayer(player_id=player_id, first=first, second=second, actual=actual, **values)


def replays(weeks: tuple[int, ...] = (5, 6)) -> tuple[list[WeekReplay], list[WeekReplay]]:
    """Two backs a week. The first source rates `a` higher, the second `b`, and `b` scores."""
    first = [
        WeekReplay(
            2026,
            week,
            (
                graded("a", projected=12.0, actual=5.0, week=week),
                graded("b", projected=10.0, actual=20.0, week=week),
            ),
        )
        for week in weeks
    ]
    second = [
        WeekReplay(
            2026,
            week,
            (
                graded("a", projected=8.0, actual=5.0, week=week),
                graded("b", projected=14.0, actual=20.0, week=week),
            ),
        )
        for week in weeks
    ]
    return first, second


def test_pair_matches_each_player_in_each_week() -> None:
    first = [
        WeekReplay(2026, 5, (graded("a", projected=10.0, actual=14.0), graded("only-first"))),
        WeekReplay(2026, 6, (graded("a", projected=11.0, actual=3.0, week=6),)),
    ]
    second = [
        WeekReplay(2026, 5, (graded("a", projected=12.0, actual=14.0), graded("only-second"))),
        WeekReplay(2026, 6, (graded("a", projected=9.0, actual=3.0, week=6),)),
    ]

    assert pair(first, second) == [
        PairedPlayer(2026, 5, "a", "RB", 10.0, 12.0, 14.0),
        PairedPlayer(2026, 6, "a", "RB", 11.0, 9.0, 3.0),
    ]


def test_accuracy_scores_both_sources_on_the_same_players() -> None:
    pairs = [paired("a", 10.0, 12.0, 14.0, week=5), paired("a", 10.0, 12.0, 13.0, week=6)]

    row, overall = compare_accuracy(pairs)

    assert row.position == "RB"
    assert overall.position == "All"
    assert row.players == 2
    # The first source missed by 4 and 3, and the second by 2 and 1.
    assert row.first == SourceScore(pytest.approx(math.sqrt(12.5)), 3.5, 3.5)
    assert row.second == SourceScore(pytest.approx(math.sqrt(2.5)), 1.5, 1.5)
    assert row.typical.value == pytest.approx(math.sqrt(2.5) - math.sqrt(12.5))
    # The squares differ by 12 in one week and 8 in the other, which puts a margin of
    # 3.92 on their average, and the two roots together turn it into points.
    assert row.typical.margin == pytest.approx(3.92 / (math.sqrt(12.5) + math.sqrt(2.5)))
    assert row.typical.shown
    # Both misses shrank by 2 in both weeks, so chance has no say in that.
    assert row.average == Difference(-2.0, 0.0)
    assert overall.first == row.first


def test_a_difference_inside_its_margin_is_not_shown() -> None:
    pairs = [paired("a", 10.0, 11.0, 14.0, week=5), paired("a", 10.0, 6.0, 13.0, week=6)]

    row = compare_accuracy(pairs)[0]

    assert row.average.value == pytest.approx(1.5)
    assert row.average.margin is not None
    assert row.average.margin > 1.5
    assert not row.average.shown


def test_one_week_has_no_margin() -> None:
    row = compare_accuracy([paired("a", 10.0, 12.0, 14.0), paired("b", 10.0, 12.0, 14.0)])[0]

    assert row.typical.margin is None
    assert not row.typical.shown


def test_accuracy_counts_a_player_either_source_rates_worth_starting() -> None:
    pairs = [
        paired("both", 9.0, 8.0, 10.0),
        paired("first", 6.0, 2.0, 10.0),
        paired("second", 1.0, 5.0, 10.0),
        paired("neither", 4.9, 4.9, 10.0),
    ]

    overall = compare_accuracy(pairs, min_points=5.0)[-1]

    assert overall.players == 3


def test_accuracy_lists_positions_in_lineup_order_then_everyone() -> None:
    pairs = [
        paired("k", 8.0, 8.0, 8.0, position="K"),
        paired("wr", 8.0, 8.0, 8.0, position="WR"),
        paired("qb", 8.0, 8.0, 8.0, position="QB"),
        paired("dl", 8.0, 8.0, 8.0, position="DL"),
    ]

    rows = compare_accuracy(pairs)

    assert [row.position for row in rows] == ["QB", "WR", "K", "DL", "All"]
    # Two sources that never miss are the same, with nothing to divide by.
    assert rows[-1].typical == Difference(0.0, None)


def test_no_accuracy_without_a_player_who_qualifies() -> None:
    assert compare_accuracy([paired("a", 1.0, 1.0, 9.0)], min_points=5.0) == []
    assert compare_accuracy([]) == []


def test_each_source_picks_its_lineup_from_the_same_roster() -> None:
    lineups = compare_lineups(pair(*replays()), SETUP, teams=1, leagues=1, seed=1)

    # One team a week holds both backs. The first source starts `a`, who scored 5, and
    # the second starts `b`, who scored 20.
    assert lineups == LineupComparison(
        lineups=2, first=5.0, second=20.0, difference=Difference(15.0, 0.0), best=20.0, differed=1.0
    )
    assert lineups is not None
    assert lineups.difference.shown


def test_lineups_are_dealt_from_the_players_the_two_sources_together_rate_best() -> None:
    pairs = [
        paired("a", 30.0, 0.0, 9.0),
        paired("b", 0.0, 28.0, 7.0),
        # Rated below both by the average of the two projections, so nobody rosters him.
        paired("c", 13.0, 13.0, 40.0),
    ]
    setup = replace(SETUP, slots=RosterSlots(("RB",), bench=1))

    lineups = compare_lineups(pairs, setup, teams=1, leagues=3, seed=1)

    assert lineups is not None
    assert lineups.lineups == 3
    assert (lineups.first, lineups.second, lineups.best) == (9.0, 7.0, 9.0)
    assert lineups.difference == Difference(-2.0, None)


def test_sources_that_agree_pick_the_same_lineups() -> None:
    first, _ = replays()

    lineups = compare_lineups(pair(first, first), SETUP, teams=1, leagues=2, seed=1)

    assert lineups is not None
    assert lineups.differed == 0.0
    assert lineups.difference.value == 0.0
    assert not lineups.difference.shown


def test_no_lineups_without_players() -> None:
    assert compare_lineups([], SETUP, teams=1, leagues=1, seed=1) is None


def position(value: float, margin: float | None) -> PositionComparison:
    score = SourceScore(6.0, 5.0, 0.0)
    return PositionComparison("All", 10, score, score, Difference(value, margin), Difference(0, 0))


def lineup(value: float, margin: float | None) -> LineupComparison:
    return LineupComparison(10, 90.0, 90.0 + value, Difference(value, margin), 110.0, 0.5)


@pytest.mark.parametrize(
    ("overall", "lineups", "expected"),
    [
        # Closer by more than the margin, and the lineups no worse.
        (position(-0.2, 0.1), lineup(1.0, 0.5), Outcome.AHEAD),
        (position(-0.2, 0.1), lineup(-0.2, 0.5), Outcome.AHEAD),
        (position(-0.2, 0.1), None, Outcome.AHEAD),
        # Closer, with lineups that scored fewer points by more than their margin.
        (position(-0.2, 0.1), lineup(-1.0, 0.5), Outcome.NOT_SHOWN),
        # Inside the margin, whatever the lineups did.
        (position(-0.05, 0.1), lineup(1.0, 0.5), Outcome.NOT_SHOWN),
        (position(0.05, 0.1), lineup(-1.0, 0.5), Outcome.NOT_SHOWN),
        (position(-0.2, None), lineup(1.0, 0.5), Outcome.NOT_SHOWN),
        # Further off by more than the margin, and the lineups no better.
        (position(0.2, 0.1), lineup(-1.0, 0.5), Outcome.BEHIND),
        (position(0.2, 0.1), lineup(0.2, 0.5), Outcome.BEHIND),
        (position(0.2, 0.1), lineup(1.0, 0.5), Outcome.NOT_SHOWN),
        (None, lineup(1.0, 0.5), Outcome.NOT_SHOWN),
    ],
)
def test_the_second_source_wins_only_beyond_the_margins(
    overall: PositionComparison | None, lineups: LineupComparison | None, expected: Outcome
) -> None:
    assert outcome(overall, lineups) is expected


def comparison(
    overall: PositionComparison | None = None,
    lineups: LineupComparison | None = None,
    setup: Setup = SETUP,
    names: tuple[str, str] = ("baseline", "model"),
) -> Comparison:
    accuracy = [] if overall is None else [overall]
    return Comparison(GENERATED, setup, names[0], names[1], 2, 10, accuracy, lineups)


def test_the_verdict_says_plainly_who_won() -> None:
    ahead = comparison(position(-0.2, 0.1), lineup(1.0, 0.5))
    behind = comparison(position(0.2, 0.1), lineup(-1.0, 0.5))
    unclear = comparison(position(-0.05, 0.1), lineup(1.0, 0.5))

    assert verdict(ahead).startswith("Result: the model beat the baseline.")
    assert verdict(behind).startswith("Result: the model did not beat the baseline.")
    assert verdict(unclear).startswith("Result: the model is not shown to beat the baseline.")
    assert verdict(comparison()) == "Result: no projection could be compared."


def test_the_fitted_seasons_are_called_out() -> None:
    fitted = comparison(setup=replace(SETUP, seasons=[2018, 2019, 2020]))
    fair = comparison(setup=replace(SETUP, seasons=[2020, 2021]))
    others = comparison(setup=replace(SETUP, seasons=[2019]), names=("baseline", "another"))

    assert fitted_note(fitted) == (
        "The model's settings were fitted on the 2013 to 2019 seasons, which include 2018 "
        "and 2019 here. Those weeks flatter the model, because its settings were chosen to "
        "suit them: replay later seasons to grade it fairly."
    )
    assert fitted_note(fair) == (
        "The model's settings were fitted on the 2013 to 2019 seasons, and on none of the "
        "seasons replayed here, so this is a fair test."
    )
    assert fitted_note(others) is None


def test_build_comparison_scores_two_replays_of_the_same_weeks() -> None:
    first, second = replays()

    built = build_comparison(first, second, SETUP, GENERATED, ("baseline", "model"))

    assert (built.weeks, built.players) == (2, 4)
    assert (built.first, built.second) == ("baseline", "model")
    assert [row.position for row in built.accuracy] == ["RB", "All"]
    assert built.overall is built.accuracy[-1]
    assert built.lineups is not None
    assert built.lineups.second == 20.0
    # The second source missed by 3 and 6 where the first missed by 7 and 10.
    assert built.outcome is Outcome.AHEAD


def test_render_text() -> None:
    first, second = replays()
    built = build_comparison(
        first, second, replace(SETUP, min_points=5.0), GENERATED, ("baseline", "model")
    )

    text = render_text(built)

    assert text.startswith(
        "Backtest of two projection sources, side by side\n"
        "Season 2026: 2 finished weeks replayed, 4 projections made by both sources.\n"
        "Scoring: standard, with 0.5 points for each reception.\n"
        "First source: the baseline, an average of each player's recent games.\n"
        "Second source: the usage model, built from snaps, targets, carries, the matchup and "
        "team totals.\n"
        "\n"
        "Typical miss, for players either source projected for 5 points or more\n"
        "  Pos   Players  baseline     model  Difference      The model was\n"
        "  RB          4      8.63      4.74  -3.89 ± 0.00    closer\n"
        "  All         4      8.63      4.74  -3.89 ± 0.00    closer\n"
        "\n"
        "Average miss and bias, for the same players\n"
        "       Average miss                          Bias\n"
        "  Pos    baseline     model  Difference        baseline     model\n"
        "  RB         8.50      4.50  -4.00 ± 0.00         +1.50     +1.50\n"
        "  All        8.50      4.50  -4.00 ± 0.00         +1.50     +1.50\n"
        "\n"
        "Lineups: 2 picked by each source from the same made-up rosters\n"
        "  Made-up leagues: 1 a week, each of 1 teams starting RB with a bench of 1 (seed 1).\n"
        "  Points a lineup scored: the baseline 5.00, the model 20.00. The difference is "
        "+15.00 ± 0.00, which is more than the margin.\n"
        "  The best lineup there was, picked with the results in hand, scored 20.00.\n"
        "  The two sources picked different starters on 100% of the rosters.\n"
        "\n"
        "Result: the model beat the baseline. Its projections were closer by more than the "
        "margin, and its lineups scored no fewer points.\n"
        "\n"
        "Both sources are scored on the same players in the same weeks."
    )
    assert "Your own rosters are not used." in text
    assert "so this is a fair test.\n" in text
    assert text.endswith(
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )


def test_render_text_with_nothing_to_compare() -> None:
    text = render_text(comparison(setup=replace(SETUP, seasons=[2025, 2026], first_week=3)))

    assert "Seasons 2025 and 2026, from week 3: 2 finished weeks replayed" in text
    assert "Typical miss\n" not in text
    assert "Average miss and bias" not in text
    assert "Lineups:" not in text
    assert "Result: no projection could be compared." in text


def test_render_text_says_when_chance_could_explain_a_difference() -> None:
    few = comparison(position(-0.2, None), lineup(1.0, None))
    inside = comparison(position(-0.05, 0.1), lineup(0.2, 0.5))
    same = comparison(position(0.0, 0.0), lineup(0.0, 0.0))

    assert "  -0.20           too few weeks to say\n" in render_text(few)
    assert "over too few weeks to say whether that is chance." in render_text(few)
    assert "-0.05 ± 0.10    no difference shown" in render_text(inside)
    assert "which is inside the margin, so no difference is shown." in render_text(inside)
    assert "+0.00 ± 0.00    the same" in render_text(same)


def test_render_text_calls_a_worse_source_further_off() -> None:
    text = render_text(comparison(position(0.2, 0.1), lineup(-1.0, 0.5)))

    assert "+0.20 ± 0.10    further off" in text
    assert "The difference is -1.00 ± 0.50, which is more than the margin." in text
