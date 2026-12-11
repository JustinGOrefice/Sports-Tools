from dataclasses import replace
from datetime import UTC, datetime

import pytest

from sports_tools.backtest.models import WeekReplay
from sports_tools.backtest.report import (
    BacktestReport,
    Setup,
    build_report,
    chart,
    difference,
    gap_line,
    headline,
    join,
    link_line,
    render_html,
    render_text,
    score_lines,
    signed,
    spread_line,
)
from sports_tools.backtest.scores import Band, GapCheck, Link, SpreadFit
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
    assert built.spread_fit is not None
    assert built.spread_fit.weeks == 2
    # The two calls stated at 80% or more are the ones whose gap is checked.
    assert built.gap is not None
    assert (built.gap.calls, built.gap.projected) == (2, 2.0)
    # The back and the receiver are teammates who could meet at the flex, in both weeks.
    assert built.link is not None
    assert built.teammates == built.link
    assert built.link.pairs == 2
    assert built.opponents is None
    # The receiver projected for 3 points is below the smallest size counted.
    assert [(row.position, row.players) for row in built.accuracy] == [
        ("QB", 2),
        ("RB", 2),
        ("All", 4),
    ]


def test_the_report_names_the_projection_source_replayed() -> None:
    text = render_text(report(replace(SETUP, source="model")))

    assert (
        "\nProjections: the usage model, built from snaps, targets, carries, the matchup and "
        "team totals.\n"
    ) in text
    assert "<p>Projections: the usage model, built from" in render_html(
        report(replace(SETUP, source="model"))
    )


def test_render_text() -> None:
    text = render_text(report())

    assert text.startswith(
        "Backtest of the projections and the start/sit confidence\n"
        "Seasons 2025 and 2026: 2 finished weeks replayed, 6 projections graded.\n"
        "Scoring: standard, with 0.5 points for each reception.\n"
        "Projections: the baseline, an average of each player's recent games.\n"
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
        "  Best-fitting spread: 0.66 times the spreads used, but these 2 weeks are too few "
        "to pin it down: spreads far narrower and far wider fit them about as well. The "
        "spreads used already hold the setting of 1.06 (SPREAD_SCALE), so the setting that "
        "fits best is 0.70, which says little yet.\n"
        "  Calls stated at 80% or more: across 2 calls the starter was projected 2.0 points "
        "ahead and finished 2.0 ahead (+0.0 ± 0.0), which is inside its margin, so the "
        "projected gaps held up.\n"
    )
    assert (
        "  Two players in the same game: 2 calls, stated 65.5%, right 100.0% "
        "(+34.5 ± 1.0, too cautious).\n"
        "  Two players in different games: 4 calls, stated 69.0%, right 50.0% "
        "(-19.0 ± 99.0, in line).\n"
        "  Link between two players in the same game: -0.32 ± 0.00 across 2 pairs who could "
        "meet in one call (teammates -0.32). 0 is no link, and 1 is two scores that rise "
        "and fall as one. The calls use a link of 0.00 (SAME_GAME_LINK), and the setting "
        "that fits these pairs best is -0.32.\n"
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
def test_spread_line_without_a_range(scale: float, ending: str) -> None:
    assert spread_line(SpreadFit(scale, None, 1), 1.0) == (
        f"Best-fitting spread: {scale:.2f} times the spreads used, {ending} "
        "The spreads used already hold the setting of 1.00 (SPREAD_SCALE), so the setting "
        f"that fits these calls best is {scale:.2f}. These calls cannot say how steady that "
        "figure is."
    )


def test_spread_line_gives_the_setting_that_fits_best() -> None:
    # The fit is measured against spreads that already hold the setting, so the setting
    # that fits best is the two multiplied.
    assert "of 1.06 (SPREAD_SCALE), so the setting that fits these calls best is 1.06." in (
        spread_line(SpreadFit(1.0, None, 1))
    )
    assert "calls best is 1.17." in spread_line(SpreadFit(1.1, None, 1), 1.06)
    assert "of 1.20 (SPREAD_SCALE), so the setting that fits these calls best is 1.08." in (
        spread_line(SpreadFit(0.9, None, 1), 1.2)
    )


def test_spread_line_gives_the_range_the_weeks_allow() -> None:
    assert spread_line(SpreadFit(1.02, 1.04, 188)) == (
        "Best-fitting spread: 1.02 times the spreads used. Anything from 0.98 to 1.06 fits "
        "these 188 weeks about as well, so the spreads are the right size as far as these "
        "weeks can tell. The spreads used already hold the setting of 1.06 (SPREAD_SCALE), "
        "so the setting that fits best is 1.08, and 1.04 to 1.12 would do about as well."
    )


def test_spread_line_says_what_narrows_a_wide_range() -> None:
    assert spread_line(SpreadFit(1.02, 1.09, 31)) == (
        "Best-fitting spread: 1.02 times the spreads used. Anything from 0.94 to 1.11 fits "
        "these 31 weeks about as well, so the spreads are the right size as far as these "
        "weeks can tell. The spreads used already hold the setting of 1.06 (SPREAD_SCALE), "
        "so the setting that fits best is 1.08, and 0.99 to 1.18 would do about as well. "
        "That range is wide because the weeks are few: more seasons narrow it, and more "
        "leagues hardly do."
    )


@pytest.mark.parametrize(("scale", "wanted"), [(1.2, "wider"), (0.8, "narrower")])
def test_spread_line_says_when_the_spreads_used_are_outside_the_range(
    scale: float, wanted: str
) -> None:
    line = spread_line(SpreadFit(scale, 1.04, 188), 1.0)

    assert line == (
        f"Best-fitting spread: {scale:.2f} times the spreads used. Anything from "
        f"{scale / 1.04:.2f} to {scale * 1.04:.2f} fits these 188 weeks about as well, so "
        f"the calls would have fitted better with {wanted} spreads. The spreads used "
        "already hold the setting of 1.00 (SPREAD_SCALE), so the setting that fits best is "
        f"{scale:.2f}, and {scale / 1.04:.2f} to {scale * 1.04:.2f} would do about as well."
    )


@pytest.mark.parametrize("margin", [1.6, 65.0])
def test_spread_line_says_when_the_weeks_cannot_pin_the_fit_down(margin: float) -> None:
    # A range from well under the spreads used to well over them says nothing.
    assert spread_line(SpreadFit(1.0, margin, 2)) == (
        "Best-fitting spread: 1.00 times the spreads used, but these 2 weeks are too few "
        "to pin it down: spreads far narrower and far wider fit them about as well. The "
        "spreads used already hold the setting of 1.06 (SPREAD_SCALE), so the setting that "
        "fits best is 1.06, which says little yet."
    )


GAP_START = (
    "Calls stated at 80% or more: across 4,321 calls the starter was projected 10.8 points "
    "ahead and finished"
)


def gap(starter: float, other: float, margin: float | None, calls: int = 4321) -> GapCheck:
    return GapCheck(0.8, calls, 10.8, starter, other, margin)


def test_the_gap_line_says_when_the_projected_gaps_held_up() -> None:
    assert gap_line(gap(-0.4, 0.1, 0.6)) == (
        f"{GAP_START} 10.3 ahead (-0.5 ± 0.6), which is inside its margin, so the projected "
        "gaps held up."
    )


def test_the_gap_line_says_when_the_gaps_were_projected_too_wide() -> None:
    assert gap_line(gap(-1.2, 0.2, 0.5)) == (
        f"{GAP_START} 9.4 ahead (-1.4 ± 0.5). The starter scored 1.2 points below his "
        "projection and the other player 0.2 points above his. So the gaps these calls rest "
        "on were projected too wide, which makes the calls too confident. That is a matter "
        "for the projections: a wider spread offsets it on average and does not cure it."
    )


def test_the_gap_line_says_when_the_gaps_were_projected_too_narrow() -> None:
    assert gap_line(gap(0.9, -0.3, 0.5)) == (
        f"{GAP_START} 12.0 ahead (+1.2 ± 0.5). The starter scored 0.9 points above his "
        "projection and the other player 0.3 points below his. So the gaps these calls rest "
        "on were projected too narrow, which makes the calls too cautious. That is a matter "
        "for the projections and not the spreads."
    )


def test_the_gap_line_needs_two_weeks_to_judge() -> None:
    assert gap_line(gap(-2.0, 0.0, None, calls=1)) == (
        "Calls stated at 80% or more: across 1 call the starter was projected 10.8 points "
        "ahead and finished 8.8 ahead (-2.0), over too few weeks to say whether that is "
        "chance."
    )


LINK_START = (
    "Link between two players in the same game: +0.01 ± 0.02 across 1,500 pairs who could "
    "meet in one call (teammates -0.03 and opponents +0.04). 0 is no link, and 1 is two "
    "scores that rise and fall as one. The calls use a link of 0.00 (SAME_GAME_LINK)"
)
IN_LINE = Band(0.0, 1.0, 700, 0.62, 0.63, 0.03)
TOO_CAUTIOUS = Band(0.0, 1.0, 700, 0.62, 0.67, 0.03)


def linked(same_game: Band | None = IN_LINE, **links: Link | None) -> BacktestReport:
    """A report whose pairs measured a link close to none, unless other links are given."""
    measured: dict[str, Link | None] = {
        "link": Link(1500, 0.012, 0.016),
        "teammates": Link(700, -0.031, 0.02),
        "opponents": Link(800, 0.04, 0.02),
    }
    return replace(report(), same_game=same_game, **(measured | links))


def test_the_link_line_says_when_the_setting_fits() -> None:
    assert link_line(linked()) == f"{LINK_START}, which fits these pairs."
    assert link_line(linked(same_game=None)) == f"{LINK_START}, which fits these pairs."


@pytest.mark.parametrize("same_game", [TOO_CAUTIOUS, Band(0.0, 1.0, 700, 0.62, 0.57, 0.03)])
def test_the_link_line_says_when_the_link_is_not_why_same_game_calls_are_off(
    same_game: Band,
) -> None:
    assert link_line(linked(same_game)) == (
        f"{LINK_START}, which fits these pairs. So the link is not why the same-game calls "
        "above are outside their margin. They are few and change with the teams dealt: try "
        "more --leagues or another --seed before reading much into them."
    )


def test_the_link_line_names_the_setting_that_fits_best() -> None:
    line = link_line(linked(TOO_CAUTIOUS, link=Link(1500, 0.152, 0.03)))

    assert line is not None
    assert line.startswith("Link between two players in the same game: +0.15 ± 0.03 across")
    assert line.endswith(
        "The calls use a link of 0.00 (SAME_GAME_LINK), and the setting that fits these "
        "pairs best is +0.15."
    )


def test_the_link_line_is_measured_against_the_setting_in_use() -> None:
    setup = replace(SETUP, applied_link=0.15)

    built = linked(link=Link(1500, 0.152, 0.03), teammates=None, opponents=Link(800, 0.17, 0.03))
    line = link_line(replace(built, setup=setup))

    assert line is not None
    assert "one call (opponents +0.17). 0 is no link" in line
    assert line.endswith("The calls use a link of 0.15 (SAME_GAME_LINK), which fits these pairs.")


def test_the_link_line_says_when_teammates_and_opponents_pull_apart() -> None:
    line = link_line(linked(teammates=Link(700, -0.2, 0.03), opponents=Link(800, 0.21, 0.03)))

    assert line is not None
    assert "(teammates -0.20 and opponents +0.21)" in line
    assert line.endswith(
        "The calls use a link of 0.00 (SAME_GAME_LINK), which fits the pairs taken together "
        "but not the teammates and opponents alone, so one setting may not be enough for both."
    )
    # A part that is only just off, inside the tolerance, is no reason to say so.
    assert link_line(linked(teammates=Link(700, -0.045, 0.01))) == (
        f"{LINK_START.replace('-0.03', '-0.04')}, which fits these pairs."
    )


def test_the_link_line_with_too_few_weeks_for_a_margin() -> None:
    one_week = Link(1, 0.1, None)

    assert link_line(linked(link=one_week, teammates=one_week, opponents=None)) == (
        "Link between two players in the same game: +0.10 across 1 pair who could meet in "
        "one call (teammates +0.10). 0 is no link, and 1 is two scores that rise and fall "
        "as one. The calls use a link of 0.00 (SAME_GAME_LINK), and these are too few weeks "
        "to say whether that fits."
    )


def test_there_is_no_link_line_without_a_pair_to_measure() -> None:
    built = linked(link=None, teammates=None, opponents=None)

    assert link_line(built) is None
    assert not any(line.startswith("Link between") for line in score_lines(built))


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0.004, "+0.00"), (-0.004, "+0.00"), (-0.028, "-0.03"), (0.3, "+0.30"), (0.0, "+0.00")],
)
def test_signed_never_shows_a_zero_below_zero(value: float, expected: str) -> None:
    assert signed(value) == expected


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
    assert "<li>Link between two players in the same game: -0.32 ± 0.00 across 2 pairs" in page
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
