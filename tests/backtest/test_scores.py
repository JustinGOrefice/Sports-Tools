import math

import pytest

from sports_tools.backtest.models import GradedCall
from sports_tools.backtest.scores import (
    ALL_POSITIONS,
    Band,
    Verdict,
    accuracy,
    bands,
    best_spread_scale,
    brier_score,
    calibration_gap,
    log_loss,
    summarize,
)
from sports_tools.lineup.confidence import chance_to_outscore
from tests.backtest.builders import call, graded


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
