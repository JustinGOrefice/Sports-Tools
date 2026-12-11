import math

import pytest

from sports_tools.backtest.models import GradedCall
from sports_tools.backtest.scores import (
    ALL_POSITIONS,
    Band,
    Link,
    Verdict,
    accuracy,
    bands,
    best_spread_scale,
    brier_score,
    calibration_gap,
    check_gap,
    fit_spread_scale,
    log_loss,
    measure_link,
    summarize,
)
from sports_tools.lineup.confidence import chance_to_outscore
from tests.backtest.builders import call, graded, pair


def test_a_band_is_the_average_stated_and_the_share_right() -> None:
    calls = [call(0.6, 1.0), call(0.7, 0.0), call(0.8, 1.0), call(0.7, 0.5)]

    band = summarize(calls, 0.6, 0.8)

    assert band is not None
    assert (band.low, band.high, band.calls) == (0.6, 0.8, 4)
    assert band.stated == pytest.approx(0.7)
    assert band.right == pytest.approx(0.625)
    assert band.difference == pytest.approx(-0.075)
    assert summarize([]) is None


def test_the_margin_treats_each_week_as_one_unit() -> None:
    # Week 5: two calls at 70%, both right. Week 6: two calls at 70%, both wrong.
    calls = [call(0.7, 1.0, 5), call(0.7, 1.0, 5), call(0.7, 0.0, 6), call(0.7, 0.0, 6)]

    band = summarize(calls)

    assert band is not None
    assert band.difference == pytest.approx(-0.2)
    # Each week's calls are off by +1 and -1 in total around that difference.
    assert band.margin == pytest.approx(1.96 * math.sqrt(2 / 1 * (1.0 + 1.0)) / 4)
    assert band.verdict is Verdict.IN_LINE


def test_calls_from_one_week_give_no_margin() -> None:
    band = summarize([call(0.7, 1.0), call(0.7, 0.0)])

    assert band is not None
    assert band.margin is None
    assert band.verdict is Verdict.TOO_FEW


@pytest.mark.parametrize(
    ("right", "verdict"),
    [
        (0.70, Verdict.IN_LINE),
        (0.66, Verdict.IN_LINE),
        (0.64, Verdict.TOO_CONFIDENT),
        (0.76, Verdict.TOO_CAUTIOUS),
        (0.74, Verdict.IN_LINE),
    ],
)
def test_a_band_is_in_line_when_its_difference_is_inside_its_margin(
    right: float, verdict: Verdict
) -> None:
    assert Band(0.6, 0.8, 100, 0.7, right, margin=0.05).verdict is verdict


def test_bands_group_the_calls_by_stated_confidence() -> None:
    stated = [0.45, 0.5, 0.549, 0.55, 0.6, 0.69, 0.8, 0.9, 1.0]
    calls = [call(confidence, 1.0) for confidence in stated]

    found = bands(calls)

    # A confidence on an edge counts in the band above it, and 100% in the last. The band
    # from 70% to 80% is empty, so it is left out.
    assert [(band.low, band.high, band.calls) for band in found] == [
        (0.5, 0.55, 3),
        (0.55, 0.6, 1),
        (0.6, 0.7, 2),
        (0.8, 0.9, 1),
        (0.9, 1.0, 2),
    ]
    assert bands([]) == []
    assert [(band.low, band.calls) for band in bands(calls, (0.0, 0.5, 1.0))] == [
        (0.0, 1),
        (0.5, 8),
    ]


def test_brier_score_and_log_loss() -> None:
    calls = [call(0.8, 1.0), call(0.6, 0.0)]

    assert brier_score(calls) == pytest.approx((0.04 + 0.36) / 2)
    assert log_loss(calls) == pytest.approx(-(math.log(0.8) + math.log(0.4)) / 2)
    assert brier_score([]) is None
    assert log_loss([]) is None


def test_a_guess_of_fifty_scores_the_same_whatever_happens() -> None:
    calls = [call(0.5, 1.0), call(0.5, 0.0), call(0.5, 0.5)]

    assert brier_score(calls) == pytest.approx((0.25 + 0.25 + 0.0) / 3)
    assert log_loss(calls) == pytest.approx(math.log(2.0))


def test_log_loss_survives_a_certain_call_that_missed() -> None:
    loss = log_loss([call(1.0, 0.0)])

    assert loss is not None
    assert math.isfinite(loss)
    assert loss > 10


def test_the_calibration_gap_weights_each_band_by_its_calls() -> None:
    found = [Band(0.5, 0.6, 30, 0.55, 0.5, None), Band(0.6, 0.7, 10, 0.65, 0.75, None)]

    assert calibration_gap(found) == pytest.approx((30 * 0.05 + 10 * 0.10) / 40)
    assert calibration_gap([]) is None


def calls_fitting(scale: float) -> list[GradedCall]:
    """Calls whose results are split exactly as spreads `scale` times as wide would have it."""
    calls = []
    for gap in (0.5, 1.0, 2.0, 4.0, 8.0):
        stated = chance_to_outscore(gap, 7.0, 0.0, 0.0)
        true = chance_to_outscore(gap, 7.0 * scale, 0.0, 0.0)
        right = round(true * 1000)
        calls += [call(stated, 1.0, gap=gap)] * right + [call(stated, 0.0, gap=gap)] * (
            1000 - right
        )
    return calls


@pytest.mark.parametrize("scale", [0.5, 1.0, 1.5])
def test_the_best_spread_scale_is_the_one_the_results_fit(scale: float) -> None:
    assert best_spread_scale(calls_fitting(scale)) == pytest.approx(scale, rel=0.02)


def test_the_best_spread_scale_needs_a_spread_to_scale() -> None:
    assert best_spread_scale([]) is None
    assert best_spread_scale([call(1.0, 1.0, spread=0.0)]) is None


def test_the_best_spread_scale_stops_at_its_limits() -> None:
    # Calls that were always right want no spread at all, and coin flips want an endless one.
    assert best_spread_scale([call(0.6, 1.0)] * 20) == pytest.approx(0.25, rel=0.01)
    assert best_spread_scale([call(0.9, 1.0, gap=9.0), call(0.9, 0.0, gap=9.0)] * 20) == (
        pytest.approx(4.0, rel=0.01)
    )


def week_fitting(scale: float, week: int, copies: int = 1) -> list[GradedCall]:
    """One week of calls whose results are split as spreads `scale` times as wide would have it."""
    calls = []
    for gap in (1.0, 3.0, 6.0):
        stated = chance_to_outscore(gap, 7.0, 0.0, 0.0)
        right = round(chance_to_outscore(gap, 7.0 * scale, 0.0, 0.0) * 100)
        calls += [call(stated, 1.0, week, gap=gap)] * right
        calls += [call(stated, 0.0, week, gap=gap)] * (100 - right)
    return calls * copies


def uneven_weeks(weeks: int, copies: int = 1) -> list[GradedCall]:
    """Weeks that fit narrower spreads and weeks that fit wider ones, turn about."""
    return [
        made
        for week in range(1, weeks + 1)
        for made in week_fitting(0.7 if week % 2 else 1.4, week, copies)
    ]


def test_the_spread_fit_comes_with_the_range_the_weeks_allow() -> None:
    fit = fit_spread_scale(uneven_weeks(8))

    assert fit is not None
    assert fit.scale == best_spread_scale(uneven_weeks(8))
    assert fit.weeks == 8
    assert fit.margin is not None
    assert fit.low is not None
    assert fit.high is not None
    # The weeks pull the fit both ways, so the range runs either side of it.
    assert fit.low < fit.scale < fit.high
    assert fit.low == pytest.approx(fit.scale / fit.margin)
    assert fit.high == pytest.approx(fit.scale * fit.margin)
    assert fit.fits(fit.scale) is True
    assert fit.fits(fit.high * 1.01) is False
    assert fit.fits(fit.low / 1.01) is False


def test_more_weeks_narrow_the_spread_fit_and_more_leagues_do_not() -> None:
    few, many = fit_spread_scale(uneven_weeks(8)), fit_spread_scale(uneven_weeks(32))
    dealt_again = fit_spread_scale(uneven_weeks(8, copies=3))

    assert few is not None
    assert many is not None
    assert dealt_again is not None
    assert few.margin is not None
    assert many.margin is not None
    assert many.scale == pytest.approx(few.scale, rel=0.001)
    # Four times the weeks halve how far chance can move the fit.
    assert math.log(many.margin) == pytest.approx(math.log(few.margin) / 2.0, rel=0.1)
    # The same weeks dealt three times over say nothing new.
    assert dealt_again.margin == pytest.approx(few.margin)


def test_weeks_that_agree_leave_the_spread_fit_no_room() -> None:
    fit = fit_spread_scale([made for week in (5, 6, 7) for made in week_fitting(1.2, week)])

    assert fit is not None
    assert fit.scale == pytest.approx(1.2, rel=0.02)
    assert fit.margin == pytest.approx(1.0, abs=0.001)


def test_the_spread_fit_has_no_range_without_two_weeks_or_a_best_fit() -> None:
    assert fit_spread_scale([]) is None
    one_week = fit_spread_scale(week_fitting(1.0, 5))
    assert one_week is not None
    assert (one_week.margin, one_week.low, one_week.high, one_week.weeks) == (None, None, None, 1)
    assert one_week.fits(1.0) is None
    # Calls that were always right want no spread at all, which is a limit and not a fit.
    at_limit = fit_spread_scale([call(0.6, 1.0, 5)] * 20 + [call(0.6, 1.0, 6)] * 20)
    assert at_limit is not None
    assert at_limit.scale == pytest.approx(0.25, rel=0.01)
    assert (at_limit.margin, at_limit.weeks) == (None, 2)


def test_the_gap_check_sets_the_projected_gap_against_the_finished_one() -> None:
    calls = [
        call(0.85, 1.0, 5, gap=10.0, starter_miss=-3.0, other_miss=1.0),
        call(0.9, 0.0, 5, gap=14.0, starter_miss=-5.0, other_miss=1.0),
        call(0.8, 1.0, 6, gap=9.0, starter_miss=-1.0, other_miss=1.0),
        # Not confident enough to count.
        call(0.79, 1.0, 6, gap=8.0, starter_miss=20.0, other_miss=-20.0),
    ]

    gap = check_gap(calls)

    assert gap is not None
    assert (gap.floor, gap.calls) == (0.8, 3)
    assert gap.projected == pytest.approx(11.0)
    assert gap.starter_miss == pytest.approx(-3.0)
    assert gap.other_miss == pytest.approx(1.0)
    assert gap.shortfall == pytest.approx(-4.0)
    assert gap.finished == pytest.approx(7.0)
    # Week 5 fell 2 further short than the average over its two calls, and week 6 made 2 up.
    assert gap.margin == pytest.approx(1.96 * math.sqrt(2.0 * (2.0**2 + 2.0**2)) / 3)
    assert gap.held is False


def test_the_gap_check_holds_when_the_shortfall_is_inside_its_margin() -> None:
    calls = [
        call(0.85, 1.0, 5, starter_miss=-3.0, other_miss=0.0),
        call(0.85, 1.0, 6, starter_miss=2.0, other_miss=0.0),
    ]

    gap = check_gap(calls)

    assert gap is not None
    assert gap.shortfall == pytest.approx(-0.5)
    assert gap.held is True


def test_the_gap_check_needs_confident_calls_and_two_weeks() -> None:
    assert check_gap([call(0.6, 1.0)]) is None
    assert check_gap([call(0.6, 1.0)], floor=0.6) is not None
    one_week = check_gap([call(0.9, 1.0, starter_miss=-2.0)])
    assert one_week is not None
    assert (one_week.margin, one_week.held) == (None, None)


def test_misses_that_rise_and_fall_as_one_are_fully_linked() -> None:
    link = measure_link([pair(1.0, 1.0, 5), pair(-2.0, -2.0, 6)])

    assert link is not None
    assert (link.pairs, link.value, link.margin) == (2, 1.0, 0.0)


def test_one_player_s_gain_being_the_other_s_loss_is_a_link_below_zero() -> None:
    link = measure_link([pair(1.0, -1.0, 5), pair(-0.5, 0.5, 6)])

    assert link is not None
    assert link.value == -1.0


def test_misses_with_nothing_in_common_have_no_link() -> None:
    # Week 5 moved together and week 6 moved apart, by as much.
    link = measure_link([pair(1.0, 1.0, 5), pair(1.0, -1.0, 6)])

    assert link is not None
    assert link.value == 0.0
    # Each week is one unit: the two sit 1 either side of the average, over a size of 2.
    assert link.margin == pytest.approx(1.96 * math.sqrt(2 * (1.0 + 1.0)) / 2.0)


def test_the_link_is_the_share_of_the_misses_the_two_have_in_common() -> None:
    link = measure_link([pair(2.0, 1.0, 5), pair(1.0, 0.0, 6), pair(-1.0, -1.0, 6)])

    assert link is not None
    # The misses multiplied come to 3, and half the sum of their squares to 4.
    assert link.value == pytest.approx(0.75)
    assert link.pairs == 3


def test_the_link_does_not_depend_on_the_size_of_the_spreads() -> None:
    # Every miss doubled, as if every spread were half the size it should be.
    pairs = [pair(1.0, 0.5, 5), pair(-1.0, 0.25, 6), pair(0.5, 1.5, 7)]
    doubled = [pair(2 * item.first, 2 * item.second, item.week) for item in pairs]
    link, wider = measure_link(pairs), measure_link(doubled)

    assert link is not None
    assert wider is not None
    assert wider.value == pytest.approx(link.value)
    assert wider.margin == pytest.approx(link.margin)


def test_a_link_needs_a_miss_to_measure_and_two_weeks_for_a_margin() -> None:
    assert measure_link([]) is None
    assert measure_link([pair(0.0, 0.0)]) is None
    one_week = measure_link([pair(1.0, 0.5), pair(0.5, 1.0)])
    assert one_week is not None
    assert one_week.margin is None


@pytest.mark.parametrize(
    ("setting", "tolerance", "expected"),
    [
        # Inside the margin of 0.02 either way, and outside it.
        (0.0, 0.0, False),
        (0.09, 0.0, True),
        (0.12, 0.0, True),
        (0.13, 0.0, False),
        # A tolerance wider than the margin counts too.
        (0.05, 0.05, True),
        (0.0, 0.05, False),
    ],
)
def test_a_setting_fits_a_link_inside_its_margin_or_the_tolerance(
    setting: float, tolerance: float, expected: bool
) -> None:
    assert Link(500, 0.1, 0.021).fits(setting, tolerance) is expected


def test_a_link_without_a_margin_cannot_say_whether_a_setting_fits() -> None:
    assert Link(5, 0.1, None).fits(0.1) is None


def test_accuracy_for_each_position_and_for_all() -> None:
    players = [
        graded("a", "WR", projected=10.0, spread=4.0, actual=13.0),
        graded("b", "WR", projected=12.0, spread=4.0, actual=7.0),
        graded("c", "QB", projected=20.0, spread=6.0, actual=33.0),
        graded("d", "DEF", projected=8.0, spread=3.0, actual=8.0),
    ]

    rows = accuracy(players)

    # Quarterbacks first, as the projections list positions, then any other position.
    assert [row.position for row in rows] == ["QB", "WR", "DEF", ALL_POSITIONS]
    receivers = rows[1]
    assert receivers.players == 2
    assert receivers.projected == pytest.approx(11.0)
    assert receivers.scored == pytest.approx(10.0)
    assert receivers.bias == pytest.approx(-1.0)
    assert receivers.typical_miss == pytest.approx(math.sqrt((9.0 + 25.0) / 2))
    assert receivers.average_miss == pytest.approx(4.0)
    # A miss of 3 is inside one spread of 4, and a miss of 5 is inside two.
    assert receivers.within_one == pytest.approx(0.5)
    assert receivers.within_two == pytest.approx(1.0)
    quarterbacks = rows[0]
    assert (quarterbacks.within_one, quarterbacks.within_two) == (0.0, 0.0)
    everyone = rows[-1]
    assert everyone.players == 4
    assert everyone.typical_miss == pytest.approx(math.sqrt((9.0 + 25.0 + 169.0 + 0.0) / 4))


def test_accuracy_counts_only_projections_of_the_smallest_size_or_more() -> None:
    players = [graded("a", projected=4.9, actual=20.0), graded("b", projected=5.0, actual=6.0)]

    rows = accuracy(players, min_points=5.0)

    assert [(row.position, row.players) for row in rows] == [("RB", 1), (ALL_POSITIONS, 1)]
    assert rows[0].typical_miss == pytest.approx(1.0)
    assert accuracy(players, min_points=30.0) == []
    assert accuracy([]) == []
