import pytest

from sports_tools.lineup.confidence import (
    SAME_GAME_LINK,
    chance_to_outscore,
    combined_spread,
    is_coin_flip,
)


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


def test_the_same_game_link_is_the_one_the_backtest_measured() -> None:
    # Zero leaves two players in one game as independent as two in different games.
    assert SAME_GAME_LINK == 0.0


def test_two_spreads_combine_as_independent_without_a_link() -> None:
    assert combined_spread(3.0, 4.0) == 5.0
    assert combined_spread(3.0, 4.0, 0.0) == 5.0


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        # Scores that rise and fall together leave less between them.
        (0.5, 13.0**0.5),
        # One player's gain being the other's loss leaves more.
        (-0.5, 37.0**0.5),
        (1.0, 1.0),
        (-1.0, 7.0),
    ],
)
def test_a_link_narrows_or_widens_the_combined_spread(link: float, expected: float) -> None:
    assert combined_spread(3.0, 4.0, link) == pytest.approx(expected)


def test_equal_spreads_that_move_as_one_leave_nothing_between_them() -> None:
    # Rounding can put the variance a hair below zero, which has no square root.
    assert combined_spread(0.1, 0.1, 1.0) == 0.0
    assert combined_spread(0.1, 0.1, 1.0 + 1e-12) == 0.0
    assert chance_to_outscore(11.0, 0.1, 10.0, 0.1, 1.0) == 1.0


def test_a_link_makes_a_call_surer_and_its_opposite_less_sure() -> None:
    apart = chance_to_outscore(14.0, 5.0, 11.0, 5.0)
    together = chance_to_outscore(14.0, 5.0, 11.0, 5.0, 0.4)
    against = chance_to_outscore(14.0, 5.0, 11.0, 5.0, -0.4)

    assert together > apart > against > 0.5
    # A link of 0.4 between equal spreads of 5 leaves a combined spread of the square
    # root of 30, and the lead of 3 points is then 0.548 standard deviations.
    assert together == pytest.approx(0.7081, abs=1e-4)
    # The other side of a linked call is still what is left of 100%.
    assert together + chance_to_outscore(11.0, 5.0, 14.0, 5.0, 0.4) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("chance", "expected"),
    [(0.5, True), (0.45, True), (0.55, True), (0.56, False), (0.44, False), (0.9, False)],
)
def test_a_call_within_five_points_of_even_is_a_coin_flip(chance: float, expected: bool) -> None:
    assert is_coin_flip(chance) is expected
