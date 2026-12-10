import math

import pytest

from sports_tools.odds.maths import (
    american_from_decimal,
    arbitrage,
    decimal_from_american,
    edge,
    equal_profit_hedge,
    expected_value,
    fair_prices,
    fair_probabilities,
    hedge_at,
    implied_probability,
    kelly_fraction,
    kelly_stake,
    overround,
    price_from_probability,
)

# Both sides of a spread at -110.
STANDARD = 1.0 + 100.0 / 110.0


@pytest.mark.parametrize(
    ("american", "decimal"),
    [(150, 2.5), (-200, 1.5), (100, 2.0), (-100, 2.0), (-110, STANDARD), (1000, 11.0)],
)
def test_decimal_from_american(american: float, decimal: float) -> None:
    assert decimal_from_american(american) == pytest.approx(decimal)


@pytest.mark.parametrize("american", [0, 99, -99, 50.5, math.nan, math.inf])
def test_american_odds_are_never_inside_a_hundred(american: float) -> None:
    with pytest.raises(ValueError, match="American odds"):
        decimal_from_american(american)


@pytest.mark.parametrize(
    ("decimal", "american"),
    [(2.5, 150), (1.5, -200), (2.0, 100), (STANDARD, -110), (11.0, 1000), (1.95, -105)],
)
def test_american_from_decimal(decimal: float, american: int) -> None:
    assert american_from_decimal(decimal) == american


@pytest.mark.parametrize("american", [-10000, -450, -110, 100, 105, 320, 25000])
def test_american_odds_survive_a_round_trip(american: int) -> None:
    assert american_from_decimal(decimal_from_american(american)) == american


@pytest.mark.parametrize("price", [1.0, 0.5, 0.0, -2.0, math.nan, math.inf])
def test_a_decimal_price_is_above_one(price: float) -> None:
    with pytest.raises(ValueError, match="decimal price"):
        implied_probability(price)
    with pytest.raises(ValueError, match="decimal price"):
        american_from_decimal(price)


def test_implied_probability_and_back() -> None:
    assert implied_probability(4.0) == 0.25
    assert price_from_probability(0.25) == 4.0
    assert price_from_probability(1.0) == 1.0


@pytest.mark.parametrize("probability", [-0.1, 1.1, math.nan])
def test_a_probability_is_between_zero_and_one(probability: float) -> None:
    with pytest.raises(ValueError, match="probability"):
        price_from_probability(probability)
    with pytest.raises(ValueError, match="probability"):
        edge(2.0, probability)


def test_an_impossible_outcome_has_no_price() -> None:
    with pytest.raises(ValueError, match="cannot happen"):
        price_from_probability(0.0)


def test_overround_is_the_margin_on_a_market() -> None:
    assert overround([STANDARD, STANDARD]) == pytest.approx(2 * 110 / 210 - 1)
    assert overround([2.0, 2.0]) == 0.0
    # The best price for each side, taken from two books, can leave a gap.
    assert overround([2.1, 2.1]) < 0.0


def test_a_market_needs_two_outcomes() -> None:
    with pytest.raises(ValueError, match="at least two outcomes"):
        overround([1.9])
    with pytest.raises(ValueError, match="at least two outcomes"):
        fair_probabilities([])


@pytest.mark.parametrize("method", ["multiplicative", "power"])
def test_an_even_market_is_fair_at_a_half_each(method: str) -> None:
    assert fair_probabilities([STANDARD, STANDARD], method) == pytest.approx((0.5, 0.5))
    assert fair_prices([STANDARD, STANDARD], method) == pytest.approx((2.0, 2.0))


def test_multiplicative_scales_every_implied_chance_alike() -> None:
    # -300 and +240: implied chances of 0.75 and 1/3.4.
    favourite, underdog = fair_probabilities([decimal_from_american(-300), 3.4])

    total = 0.75 + 1 / 3.4
    assert favourite == pytest.approx(0.75 / total)
    assert underdog == pytest.approx((1 / 3.4) / total)
    assert favourite + underdog == pytest.approx(1.0)


def test_power_takes_more_of_the_margin_from_the_longer_price() -> None:
    prices = [decimal_from_american(-300), 3.4]

    scaled = fair_probabilities(prices)
    powered = fair_probabilities(prices, "power")

    assert sum(powered) == pytest.approx(1.0)
    assert powered[1] < scaled[1]
    assert powered[0] > scaled[0]
    # Each fair chance is the implied chance raised to one exponent.
    exponent = math.log(powered[0]) / math.log(0.75)
    assert math.log(powered[1]) / math.log(1 / 3.4) == pytest.approx(exponent)
    assert exponent > 1.0


def test_power_handles_many_outcomes_and_prices_with_no_margin() -> None:
    three_way = fair_probabilities([2.2, 3.3, 3.6], "power")
    assert sum(three_way) == pytest.approx(1.0)
    assert three_way[0] > three_way[1] > three_way[2]

    assert fair_probabilities([4.0, 4.0, 2.0], "power") == pytest.approx((0.25, 0.25, 0.5))


def test_power_shrinks_prices_that_are_better_than_fair() -> None:
    # The best prices from several books can imply chances that add up to less than 1.
    prices = [2.6, 2.6, 4.5]
    assert overround(prices) < 0.0

    fair = fair_probabilities(prices, "power")

    assert sum(fair) == pytest.approx(1.0)
    assert all(chance > 1 / price for chance, price in zip(fair, prices, strict=True))


def test_power_finds_a_large_exponent_for_very_short_prices() -> None:
    assert fair_probabilities([1.0001, 1.0001], "power") == pytest.approx((0.5, 0.5))


def test_an_unknown_method_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown way"):
        fair_probabilities([2.0, 2.0], "shin")


def test_edge_is_the_expected_profit_for_each_unit_staked() -> None:
    assert edge(2.1, 0.5) == pytest.approx(0.05)
    assert edge(STANDARD, 0.5) == pytest.approx(-1 / 22)
    assert edge(2.0, 0.5) == 0.0


def test_expected_value_of_a_cash_bet() -> None:
    assert expected_value(100, 2.1, 0.5) == pytest.approx(5.0)
    assert expected_value(110, STANDARD, 0.5) == pytest.approx(-5.0)
    assert expected_value(0, 2.1, 0.5) == 0.0


def test_expected_value_of_a_bonus_bet_counts_only_the_profit() -> None:
    # A $50 bonus bet at +300 that wins a quarter of the time: 50 * 0.25 * 3.
    assert expected_value(50, 4.0, 0.25, stake_returned=False) == pytest.approx(37.5)
    # It never costs anything, so it is never worth less than nothing.
    assert expected_value(50, 4.0, 0.0, stake_returned=False) == 0.0


@pytest.mark.parametrize("stake", [-1.0, math.nan, math.inf])
def test_an_amount_of_money_is_zero_or_more(stake: float) -> None:
    with pytest.raises(ValueError, match="amount of money"):
        expected_value(stake, 2.0, 0.5)
    with pytest.raises(ValueError, match="amount of money"):
        arbitrage([2.0, 2.0], stake)
    with pytest.raises(ValueError, match="amount of money"):
        kelly_stake(stake, 2.0, 0.6)


def test_an_equal_profit_hedge_of_a_cash_bet() -> None:
    # $100 at +150, hedged at +100: the first bet returns 250, so the hedge is 125.
    hedge = equal_profit_hedge(100, 2.5, 2.0)

    assert hedge.stake == pytest.approx(125.0)
    assert hedge.profit_if_bet_wins == pytest.approx(25.0)
    assert hedge.profit_if_hedge_wins == pytest.approx(25.0)
    assert hedge.guaranteed == pytest.approx(25.0)


def test_an_equal_profit_hedge_can_lock_in_a_loss() -> None:
    hedge = equal_profit_hedge(110, STANDARD, STANDARD)

    assert hedge.stake == pytest.approx(110.0)
    assert hedge.guaranteed == pytest.approx(-10.0)


def test_hedging_a_bonus_bet_fixes_the_cash_it_converts_to() -> None:
    # A $100 bonus bet at +300 pays 300 in profit. Hedged at -350 it converts to 66.67.
    hedge_price = decimal_from_american(-350)
    hedge = equal_profit_hedge(100, 4.0, hedge_price, stake_returned=False)

    assert hedge.stake == pytest.approx(300 / hedge_price)
    assert hedge.profit_if_bet_wins == pytest.approx(300 - 300 / hedge_price)
    assert hedge.profit_if_hedge_wins == pytest.approx(hedge.profit_if_bet_wins)
    assert hedge.guaranteed == pytest.approx(66.67, abs=0.01)


def test_a_bonus_bet_converts_better_at_longer_odds() -> None:
    # Two markets with the same margin. The longer price keeps more of the bonus.
    other_side = 1 / (2 / STANDARD - 1 / 5.0)
    assert overround([5.0, other_side]) == pytest.approx(overround([STANDARD, STANDARD]))

    short = equal_profit_hedge(100, STANDARD, STANDARD, stake_returned=False)
    long = equal_profit_hedge(100, 5.0, other_side, stake_returned=False)

    assert short.guaranteed == pytest.approx(43.29, abs=0.01)
    assert long.guaranteed == pytest.approx(60.95, abs=0.01)


def test_hedge_at_gives_the_profit_either_way_for_a_rounded_stake() -> None:
    hedge = hedge_at(100, 2.5, 120.0, 2.0)

    assert hedge.stake == 120.0
    assert hedge.profit_if_bet_wins == pytest.approx(30.0)
    assert hedge.profit_if_hedge_wins == pytest.approx(20.0)
    assert hedge.guaranteed == pytest.approx(20.0)


def test_hedge_at_with_no_hedge_is_the_bet_alone() -> None:
    cash = hedge_at(100, 2.5, 0.0, 2.0)
    bonus = hedge_at(100, 2.5, 0.0, 2.0, stake_returned=False)

    assert (cash.profit_if_bet_wins, cash.profit_if_hedge_wins) == (150.0, -100.0)
    assert (bonus.profit_if_bet_wins, bonus.profit_if_hedge_wins) == (150.0, 0.0)


def test_arbitrage_when_two_books_disagree() -> None:
    result = arbitrage([2.1, 2.1], 1000)

    assert result.exists
    assert result.stakes == pytest.approx((500.0, 500.0))
    assert result.profit == pytest.approx(50.0)


def test_arbitrage_stakes_return_the_same_amount_whichever_outcome_wins() -> None:
    prices = [1.5, 3.4]
    result = arbitrage(prices, 100)

    assert sum(result.stakes) == pytest.approx(100.0)
    returns = [stake * price for stake, price in zip(result.stakes, prices, strict=True)]
    assert returns[0] == pytest.approx(returns[1])
    assert result.profit == pytest.approx(returns[0] - 100)
    assert result.exists


def test_covering_one_books_market_costs_its_margin() -> None:
    result = arbitrage([STANDARD, STANDARD], 220)

    assert not result.exists
    assert result.profit == pytest.approx(-10.0)
    assert not arbitrage([2.0, 2.0], 100).exists


def test_arbitrage_across_three_outcomes() -> None:
    result = arbitrage([3.2, 3.5, 3.6], 300)

    assert result.exists
    assert len(result.stakes) == 3
    assert result.stakes[0] > result.stakes[1] > result.stakes[2]


def test_kelly_fraction() -> None:
    # A 55% chance at even money: an edge of 0.10 over profit odds of 1.
    assert kelly_fraction(2.0, 0.55) == pytest.approx(0.10)
    # A 30% chance at +300: an edge of 0.20 over profit odds of 3.
    assert kelly_fraction(4.0, 0.30) == pytest.approx(0.2 / 3)


def test_kelly_stakes_nothing_without_an_edge() -> None:
    assert kelly_fraction(STANDARD, 0.5) == 0.0
    assert kelly_fraction(2.0, 0.5) == 0.0
    assert kelly_stake(1000, STANDARD, 0.5) == 0.0


def test_kelly_stake_takes_a_fraction_and_respects_a_cap() -> None:
    assert kelly_stake(1000, 2.0, 0.55) == pytest.approx(100.0)
    assert kelly_stake(1000, 2.0, 0.55, fraction=0.25) == pytest.approx(25.0)
    assert kelly_stake(1000, 2.0, 0.55, fraction=0.25, max_stake=20) == 20
    assert kelly_stake(1000, 2.0, 0.55, fraction=0.25, max_stake=50) == pytest.approx(25.0)


@pytest.mark.parametrize("fraction", [0.0, -0.5, 1.5, math.nan])
def test_the_kelly_fraction_is_above_zero_and_at_most_one(fraction: float) -> None:
    with pytest.raises(ValueError, match="Kelly fraction"):
        kelly_stake(1000, 2.0, 0.55, fraction=fraction)


def test_a_stake_cap_cannot_be_negative() -> None:
    with pytest.raises(ValueError, match="amount of money"):
        kelly_stake(1000, 2.0, 0.55, max_stake=-1)
