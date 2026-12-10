import pytest

from sports_tools.lineup.confidence import chance_to_outscore, is_coin_flip


def test_equal_projections_are_even() -> None:
    assert chance_to_outscore(12.0, 5.0, 12.0, 7.0) == pytest.approx(0.5)


def test_a_lead_of_one_combined_standard_deviation() -> None:
    # Spreads of 3 and 4 combine to 5, and a normal variable is below one standard
    # deviation above its mean 84.13% of the time.
    assert chance_to_outscore(15.0, 3.0, 10.0, 4.0) == pytest.approx(0.8413, abs=1e-4)


def test_the_two_sides_of_a_call_add_up_to_one() -> None:
    ahead = chance_to_outscore(14.0, 6.0, 11.5, 5.0)
    behind = chance_to_outscore(11.5, 5.0, 14.0, 6.0)

    assert ahead > 0.5 > behind
    assert ahead + behind == pytest.approx(1.0)


def test_a_wider_spread_pulls_a_call_towards_even() -> None:
    assert chance_to_outscore(14.0, 2.0, 11.0, 2.0) > chance_to_outscore(14.0, 8.0, 11.0, 8.0)


@pytest.mark.parametrize(
    ("points", "other_points", "expected"), [(10.0, 9.0, 1.0), (9.0, 10.0, 0.0), (9.0, 9.0, 0.5)]
)
def test_projections_that_never_miss_are_certain(
    points: float, other_points: float, expected: float
) -> None:
    assert chance_to_outscore(points, 0.0, other_points, 0.0) == expected


@pytest.mark.parametrize(
    ("chance", "expected"),
    [(0.5, True), (0.45, True), (0.55, True), (0.56, False), (0.44, False), (0.9, False)],
)
def test_a_call_within_five_points_of_even_is_a_coin_flip(chance: float, expected: bool) -> None:
    assert is_coin_flip(chance) is expected
