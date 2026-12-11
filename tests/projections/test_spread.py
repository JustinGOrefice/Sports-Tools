import math

import pytest

from sports_tools.projections.baseline import Baseline, BaselineConfig
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.projections.spread import (
    DEFAULT_SPREAD,
    MIN_SAMPLES,
    SPREAD_SCALE,
    Sample,
    SpreadModel,
    backtest,
    backtest_weeks,
)
from sports_tools.sleeper.models import ScoringSettings
from tests.fakes import game, log


def samples(position: str, projected: float, miss: float, count: int = MIN_SAMPLES) -> list[Sample]:
    """Past projections that all missed by the same amount, half of them each way."""
    return [
        Sample(position, projected, projected + (miss if index % 2 else -miss))
        for index in range(count)
    ]


def test_the_spread_is_the_root_mean_square_miss() -> None:
    history = [Sample("WR", 8.0, 8.0 + miss) for miss in (3.0, -4.0)] * (MIN_SAMPLES // 2)

    model = SpreadModel(history)

    assert model.samples == MIN_SAMPLES
    assert model.typical_miss("WR", 8.0) == pytest.approx(math.sqrt((9 + 16) / 2))


def test_the_spread_depends_on_position_and_projection_size() -> None:
    model = SpreadModel(
        [
            *samples("WR", 3.0, 2.0),
            *samples("WR", 12.0, 6.0),
            *samples("QB", 12.0, 9.0),
        ]
    )

    assert model.typical_miss("WR", 4.9) == pytest.approx(2.0)
    assert model.typical_miss("WR", 10.0) == pytest.approx(6.0)
    assert model.typical_miss("QB", 14.9) == pytest.approx(9.0)


def test_a_thin_group_borrows_from_the_nearest_group_of_its_position() -> None:
    model = SpreadModel(
        [
            *samples("WR", 3.0, 2.0),
            *samples("WR", 17.0, 8.0),
            *samples("WR", 25.0, 30.0, count=MIN_SAMPLES - 1),
        ]
    )

    # 25 points is nearest the 15 to 20 group, and 12 is as near the small group as the large.
    assert model.typical_miss("WR", 25.0) == pytest.approx(8.0)
    assert model.typical_miss("WR", 8.0) == pytest.approx(2.0)
    assert model.typical_miss("WR", 12.0) == pytest.approx(8.0)


def test_a_thin_position_uses_its_own_history_then_everyone_s() -> None:
    spread_out = [
        sample for projected in (3.0, 8.0, 12.0) for sample in samples("TE", projected, 5.0, 10)
    ]
    model = SpreadModel([*spread_out, *samples("WR", 8.0, 3.0)])

    # No tight-end group has enough history, but the position as a whole does.
    assert model.typical_miss("TE", 8.0) == pytest.approx(5.0)
    # Kickers have no history at all, so they get the typical miss across every position.
    assert model.typical_miss("K", 8.0) == pytest.approx(math.sqrt((30 * 25 + 30 * 9) / 60))


def test_the_default_spread_when_there_is_too_little_history() -> None:
    assert SpreadModel([]).typical_miss("WR", 10.0) == DEFAULT_SPREAD
    assert SpreadModel(samples("WR", 10.0, 2.0, count=5)).typical_miss("QB", 10.0) == DEFAULT_SPREAD


def test_every_spread_is_the_typical_miss_widened_by_the_setting() -> None:
    # The backtest of the 2025 and 2026 seasons fitted best with every spread 6% wider.
    assert SPREAD_SCALE == 1.06
    model = SpreadModel([*samples("WR", 3.0, 2.0), *samples("QB", 12.0, 9.0)])

    assert model.scale == SPREAD_SCALE
    assert model.spread("WR", 3.0) == pytest.approx(2.0 * 1.06)
    assert model.spread("QB", 12.0) == pytest.approx(9.0 * 1.06)
    # A position with no history of its own, and a model with none at all, are widened too.
    assert model.spread("K", 8.0) == pytest.approx(SPREAD_SCALE * model.typical_miss("K", 8.0))
    assert SpreadModel([]).spread("WR", 10.0) == pytest.approx(SPREAD_SCALE * DEFAULT_SPREAD)


def test_a_spread_model_can_be_given_another_scale() -> None:
    history = samples("WR", 8.0, 3.0)

    assert SpreadModel(history, scale=1.0).spread("WR", 8.0) == pytest.approx(3.0)
    assert SpreadModel(history, scale=1.5).spread("WR", 8.0) == pytest.approx(4.5)
    assert SpreadModel(history, scale=1.5).typical_miss("WR", 8.0) == pytest.approx(3.0)


def test_backtest_weeks_are_finished_weeks_before_this_one() -> None:
    schedule = Schedule(
        [
            game(2, "KC", "DAL", season=2024, played=True),
            game(3, "KC", "DAL", season=2025, played=True),
            game(4, "KC", "DAL", season=2025, played=True),
            game(4, "SEA", "NYJ", season=2025, played=True),
            game(17, "KC", "DAL", season=2025, played=True),
            game(4, "KC", "DAL", played=True),
            game(5, "KC", "DAL", played=True),
            game(6, "KC", "DAL", played=False),
            game(7, "KC", "DAL", played=True),
        ]
    )

    assert backtest_weeks(schedule, 2026, 6) == [(2025, 4), (2025, 17), (2026, 4), (2026, 5)]


def test_backtest_pairs_each_projection_with_what_the_player_scored() -> None:
    logs = {
        "steady": [log(week, "KC", "DAL", rec_yd=50.0) for week in (1, 2, 3)],
        "improving": [log(week, "KC", "DAL", rec_yd=10.0 * week) for week in (1, 2, 3)],
        "missed week 3": [log(week, "DAL", "KC", rec_yd=80.0) for week in (1, 2)],
    }
    schedule = Schedule([game(week, "KC", "DAL", played=True) for week in (1, 2, 3)])
    data = Dataset(logs, dict.fromkeys(logs, "WR"), schedule)
    baseline = Baseline(data, BaselineConfig(decay=1.0, last_season=1.0, prior_games=0.0))
    scoring = ScoringSettings({"rec_yd": 0.1})

    result = backtest(baseline, data, scoring, [(2026, 3)])

    assert sorted(result, key=lambda sample: sample.actual) == [
        Sample("WR", pytest.approx(1.5), pytest.approx(3.0)),
        Sample("WR", pytest.approx(5.0), pytest.approx(5.0)),
    ]
