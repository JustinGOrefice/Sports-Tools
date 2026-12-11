from datetime import UTC, datetime

import pytest

from sports_tools.backtest.models import WeekReplay
from sports_tools.backtest.report import (
    BacktestReport,
    Setup,
    build_report,
    chart,
    difference,
    headline,
    join,
    render_html,
    render_text,
    score_lines,
    spread_line,
)
from sports_tools.backtest.scores import Band
from sports_tools.sleeper.models import RosterSlots
from tests.backtest.builders import call, graded

GENERATED = datetime(2026, 12, 10, 23, 30, tzinfo=UTC)
SETUP = Setup(
    seasons=[2025, 2026],
    scoring="standard, with 0.5 points for each reception",
    slots=RosterSlots(("QB", "RB", "FLEX"), bench=2),
    teams=12,
    leagues=5,
    seed=1,
    min_points=5.0,
)


def week(number: int) -> WeekReplay:
    players = (
        graded("qb", "QB", projected=20.0, spread=6.0, actual=26.0, week=number),
        graded("rb", "RB", projected=12.0, spread=5.0, actual=9.0, week=number),
        graded("wr", "WR", projected=3.0, spread=3.0, actual=14.0, week=number),
    )
    return WeekReplay(2026, number, players)


def report(setup: Setup = SETUP) -> BacktestReport:
    calls = [
        call(0.52, 1.0, 5),
        call(0.53, 0.0, 6),
        call(0.65, 1.0, 5, same_game=True),
        call(0.66, 1.0, 6, same_game=True),
        call(0.85, 1.0, 5),
        call(0.86, 0.0, 6),
    ]
    return build_report([week(5), week(6)], calls, setup, GENERATED)


def test_build_report_scores_the_calls_and_the_projections() -> None:
    built = report()

    assert (built.weeks, built.projections) == (2, 6)
    assert [(band.low, band.calls) for band in built.bands] == [(0.5, 2), (0.6, 2), (0.8, 2)]
    assert built.overall is not None
    assert built.overall.calls == 6
    assert built.same_game is not None
    assert built.same_game.calls == 2
    assert built.other_games is not None
    assert built.other_games.calls == 4
    assert built.brier == pytest.approx(
        (0.48**2 + 0.53**2 + 0.35**2 + 0.34**2 + 0.15**2 + 0.86**2) / 6
    )
    assert built.log_loss is not None
    assert built.calibration_gap is not None
    assert built.spread_scale is not None
    # The receiver projected for 3 points is below the smallest size counted.
    assert [(row.position, row.players) for row in built.accuracy] == [
        ("QB", 2),
        ("RB", 2),
        ("All", 4),
    ]


def test_render_text() -> None:
    text = render_text(report())

    assert text.startswith(
        "Backtest of the projections and the start/sit confidence\n"
        "Seasons 2025 and 2026: 2 finished weeks replayed, 6 projections graded.\n"
        "Scoring: standard, with 0.5 points for each reception.\n"
        "Made-up leagues: 5 a week, each of 12 teams starting QB, RB, FLEX with a bench of 2 "
        "(seed 1).\n"
        "Spreads: the typical past miss times 1.06, the setting the weekly commands use "
        "(SPREAD_SCALE).\n"
        "\n"
        "Start/sit calls: 6 graded\n"
        "  Stated          Calls   Average    Right   Difference      Verdict\n"
        "  50% to 55%          2     52.5%    50.0%   -2.5 ± 99.0     in line\n"
        "  60% to 70%          2     65.5%   100.0%   +34.5 ± 1.0     too cautious\n"
        "  80% to 90%          2     85.5%    50.0%   -35.5 ± 99.0    in line\n"
        "  All calls           6     67.8%    66.7%   -1.2 ± 66.3     in line\n"
        "\n"
        "  The calls said 67.8% on average and were right 66.7% of the time, which is in line "
        "with each other.\n"
        "  Brier score: 0.252. A 50% guess on every call scores 0.250, and lower is better.\n"
        "  Log loss: 0.731. A 50% guess scores 0.693.\n"
        "  Average gap between stated and right across the bands: 24.2 points.\n"
        "  Best-fitting spread: 0.66 times the spreads used, so the calls would have fitted "
        "best with every spread 34% narrower. The spreads used already hold the setting of "
        "1.06, so the setting that fits these calls best is 0.70.\n"
    )
    assert (
        "  Two players in the same game: 2 calls, stated 65.5%, right 100.0% "
        "(+34.5 ± 1.0, too cautious).\n"
        "  Two players in different games: 4 calls, stated 69.0%, right 50.0% "
        "(-19.0 ± 99.0, in line).\n"
        "\n"
        "Projections against results, for players projected for 5 points or more\n"
        "  Pos   Players  Projected  Scored   Bias  Typical miss  Average miss  Within 1"
        "  Within 2\n"
        "  QB          2       20.0    26.0   +6.0           6.0           6.0      100%"
        "      100%\n"
        "  RB          2       12.0     9.0   -3.0           3.0           3.0      100%"
        "      100%\n"
        "  All         4       16.0    17.5   +1.5           4.7           4.5      100%"
        "      100%\n"
    ) in text
    assert text.endswith(
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )
    assert "Your own rosters are not used" in text


def test_render_text_for_one_season_from_a_later_week_with_every_projection() -> None:
    setup = Setup([2026], "the rules of Synthetic League", SETUP.slots, 10, 1, 4, first_week=4)

    text = render_text(build_report([week(5)], [call(0.7, 1.0)], setup, GENERATED))

    assert "Season 2026, from week 4: 1 finished week replayed, 3 projections graded." in text
    assert "Scoring: the rules of Synthetic League." in text
    assert "Made-up leagues: 1 a week, each of 10 teams" in text
    assert (
        "  70% to 80%          1     70.0%   100.0%   +30.0           too few weeks to say" in text
    )
    assert "over too few weeks to say whether that gap is chance." in text
    assert "\nProjections against results\n" in text
    assert "  WR          1        3.0    14.0  +11.0" in text


def test_render_text_without_calls_or_projections() -> None:
    text = render_text(build_report([WeekReplay(2026, 1, ())], [], SETUP, GENERATED))

    assert "No start/sit call could be graded." in text
    assert "Brier" not in text
    assert "Projections against results" not in text


def test_score_lines_are_empty_without_calls() -> None:
    assert score_lines(build_report([WeekReplay(2026, 1, ())], [], SETUP, GENERATED)) == []


@pytest.mark.parametrize(
    ("items", "expected"),
    [([], ""), (["2026"], "2026"), (["a", "b"], "a and b"), (["a", "b", "c"], "a, b and c")],
)
def test_join(items: list[str], expected: str) -> None:
    assert join(items) == expected


def test_difference_is_in_percentage_points() -> None:
    assert difference(Band(0.6, 0.7, 10, 0.65, 0.6, 0.021)) == "-5.0 ± 2.1"
    assert difference(Band(0.6, 0.7, 10, 0.65, 0.7, None)) == "+5.0"


@pytest.mark.parametrize(
    ("right", "margin", "ending"),
    [
        (0.70, 0.02, "which is in line with each other."),
        (0.60, 0.02, "so the confidence figures ran too high."),
        (0.80, 0.02, "so the confidence figures ran too low."),
        (0.60, None, "over too few weeks to say whether that gap is chance."),
    ],
)
def test_headline(right: float, margin: float | None, ending: str) -> None:
    band = Band(0.0, 1.0, 500, 0.7, right, margin)

    assert headline(band) == (
        f"The calls said 70.0% on average and were right {right:.1%} of the time, {ending}"
    )


@pytest.mark.parametrize(
    ("scale", "ending"),
    [
        (1.03, "so the spreads are about the right size for these calls."),
        (0.96, "so the spreads are about the right size for these calls."),
        (1.2, "so the calls would have fitted best with every spread 20% wider."),
        (0.8, "so the calls would have fitted best with every spread 20% narrower."),
    ],
)
def test_spread_line(scale: float, ending: str) -> None:
    assert spread_line(scale, 1.0) == (
        f"Best-fitting spread: {scale:.2f} times the spreads used, {ending} "
        "The spreads used already hold the setting of 1.00, so the setting that fits these "
        f"calls best is {scale:.2f}."
    )


def test_spread_line_gives_the_setting_that_fits_best() -> None:
    # The fit is measured against spreads that already hold the setting, so the setting
    # that fits best is the two multiplied.
    assert spread_line(1.0).endswith(
        "The spreads used already hold the setting of 1.06, so the setting that fits these "
        "calls best is 1.06."
    )
    assert spread_line(1.1, 1.06).endswith("calls best is 1.17.")
    assert spread_line(0.9, 1.2).endswith(
        "The spreads used already hold the setting of 1.20, so the setting that fits these "
        "calls best is 1.08."
    )


def test_the_chart_places_each_band_against_the_even_line() -> None:
    svg = chart(
        [
            Band(0.5, 0.55, 40, 0.4, 0.4, 0.05),
            Band(0.9, 1.0, 40, 1.0, 1.0, None),
            Band(0.6, 0.7, 40, 0.7, 0.2, 0.05),
        ]
    )

    assert svg.startswith('<svg viewBox="0 0 320 320" role="img"')
    assert svg.endswith("</svg>")
    # The even line runs corner to corner, and a calibrated band sits on it.
    assert '<line class="even" x1="40.0" y1="280.0" x2="280.0" y2="40.0"/>' in svg
    assert '<circle class="band" cx="40.0" cy="280.0" r="4">' in svg
    assert '<circle class="band" cx="280.0" cy="40.0" r="4">' in svg
    # A band with a margin has a bar, and one off the chart is held at its edge.
    assert svg.count('<line class="band"') == 2
    assert '<circle class="band" cx="160.0" cy="280.0" r="4">' in svg
    assert "<title>60% to 70%: stated 70.0%, right 20.0%</title>" in svg
    assert svg.count("<circle") == 3


def test_render_html_is_one_page_that_loads_nothing() -> None:
    setup = Setup([2026], "the rules of <b>Rivals & Co</b>", SETUP.slots, 12, 5, 1, min_points=5.0)
    built = report(setup)

    page = render_html(built)

    assert page.startswith("<!doctype html>")
    assert "<title>Backtest of the projections and the start/sit confidence</title>" in page
    assert "Generated 2026-12-10 23:30 UTC." in page
    assert "<h2>Start/sit calls: 6 graded</h2>" in page
    assert "<svg " in page
    assert "<td>60% to 70%</td><td>2</td><td>65.5%</td><td>100.0%</td>" in page
    assert "<td>+34.5 ± 1.0</td><td>too cautious</td>" in page
    assert "<td>All calls</td><td>6</td>" in page
    assert "<li>Brier score: 0.252." in page
    assert (
        "<h2>Projections against results, for players projected for 5 points or more</h2>" in page
    )
    assert "<td>QB</td><td>2</td><td>20.0</td><td>26.0</td><td>+6.0</td>" in page
    assert "nflverse (CC BY 4.0)" in page
    # A league's name is escaped, and nothing is fetched from anywhere.
    assert "the rules of &lt;b&gt;Rivals &amp; Co&lt;/b&gt;" in page
    assert "<b>Rivals" not in page
    for loaded in ("http://", "https://", "<script", "<link", "<img", "@import", "url("):
        assert loaded not in page


def test_render_html_without_calls_or_projections() -> None:
    page = render_html(build_report([WeekReplay(2026, 1, ())], [], SETUP, GENERATED))

    assert "<p>No start/sit call could be graded.</p>" in page
    assert "<svg" not in page
    assert "Projections against results" not in page
