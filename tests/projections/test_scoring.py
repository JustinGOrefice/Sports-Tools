import pytest

from sports_tools.projections.base import PointsProjection, StatProjection
from sports_tools.projections.scoring import score
from sports_tools.sleeper.models import ScoringSettings


class SizeSpreads:
    """A spread that records what it was asked for: a tenth of the projection, or 1 for a QB."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, float]] = []

    def spread(self, position: str, projected: float) -> float:
        self.asked.append((position, projected))
        return 1.0 if position == "QB" else projected / 10


def test_a_stat_line_is_scored_under_the_league_s_rules() -> None:
    receiver = StatProjection("1", "WR", {"rec": 5.0, "rec_yd": 60.0, "rush_yd": 9.0}, games=8)
    spreads = SizeSpreads()

    # Rushing is not scored here, so 5 catches at 1 and 60 yards at 0.1 make 11 points.
    result = score(receiver, ScoringSettings({"rec": 1.0, "rec_yd": 0.1}), spreads)

    assert result == PointsProjection("1", pytest.approx(11.0), pytest.approx(1.1))
    assert spreads.asked == [("WR", pytest.approx(11.0))]


def test_the_same_line_is_worth_different_points_in_different_leagues() -> None:
    receiver = StatProjection("1", "WR", {"rec": 5.0, "rec_yd": 60.0}, games=8)

    half_point = score(receiver, ScoringSettings({"rec": 0.5, "rec_yd": 0.1}), SizeSpreads())
    standard = score(receiver, ScoringSettings({"rec_yd": 0.1}), SizeSpreads())

    assert (half_point.mean, standard.mean) == (pytest.approx(8.5), pytest.approx(6.0))
    assert half_point.sd > standard.sd


def test_the_spread_depends_on_the_position() -> None:
    passer = StatProjection("2", "QB", {"pass_yd": 250.0}, games=8)

    result = score(passer, ScoringSettings({"pass_yd": 0.04}), SizeSpreads())

    assert (result.mean, result.sd) == (pytest.approx(10.0), 1.0)
