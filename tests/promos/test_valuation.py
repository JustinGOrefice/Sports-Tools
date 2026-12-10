import pytest

from sports_tools.odds.maths import equal_profit_hedge, expected_value
from sports_tools.promos import valuation
from sports_tools.promos.valuation import Position


def test_a_position_is_valued_by_its_two_results() -> None:
    position = Position(10.0, 15.0, -10.0)

    assert position.expected_value(0.4) == pytest.approx(0.4 * 15.0 - 0.6 * 10.0)
    assert position.expected_value(1.0) == 15.0
    with pytest.raises(ValueError, match="probability"):
        position.expected_value(1.2)


def test_a_position_is_hedged_to_the_same_profit_either_way() -> None:
    # Up 150 or down 50: 100 at even money on the other side leaves 50 either way.
    hedge = Position(50.0, 150.0, -50.0).hedge(2.0)

    assert hedge.stake == 100.0
    assert hedge.profit_if_bet_wins == 50.0
    assert hedge.profit_if_hedge_wins == 50.0
    assert hedge.guaranteed == 50.0


def test_a_hedge_stake_is_rounded_to_cents() -> None:
    hedge = Position(25.0, 70.0, 0.0).hedge(1.3)

    assert hedge.stake == 53.85
    assert hedge.profit_if_bet_wins == pytest.approx(16.15)
    assert hedge.profit_if_hedge_wins == pytest.approx(53.85 * 0.3)
    with pytest.raises(ValueError, match="price"):
        Position(25.0, 70.0, 0.0).hedge(1.0)


def test_a_bonus_bet_pays_only_the_profit() -> None:
    position = valuation.bonus_bet(25.0, 3.8)

    assert position == Position(25.0, pytest.approx(70.0), 0.0)
    # The odds library values a bonus bet the same way.
    assert position.expected_value(0.25) == pytest.approx(
        expected_value(25.0, 3.8, 0.25, stake_returned=False)
    )
    exact = equal_profit_hedge(25.0, 3.8, 1.3, stake_returned=False)
    assert position.hedge(1.3).guaranteed == pytest.approx(exact.guaranteed, abs=0.01)


def test_a_bonus_bet_converts_more_at_longer_prices() -> None:
    # At a fair price, the cash share is 1 - 1/price.
    short = valuation.bonus_bet(100.0, 1.5).expected_value(1 / 1.5)
    long = valuation.bonus_bet(100.0, 5.0).expected_value(1 / 5.0)

    assert short == pytest.approx(100.0 / 3)
    assert long == pytest.approx(80.0)


def test_a_boost_raises_the_profit() -> None:
    assert valuation.boosted_price(2.5, 0.3) == pytest.approx(2.95)
    assert valuation.boosted_price(2.5, 0.0) == 2.5
    with pytest.raises(ValueError, match="boost"):
        valuation.boosted_price(2.5, -0.1)


def test_a_profit_boost() -> None:
    position = valuation.profit_boost(50.0, 2.5, 0.3)

    assert position == Position(50.0, pytest.approx(97.5), -50.0)
    assert position.expected_value(0.4) == pytest.approx(
        expected_value(50.0, valuation.boosted_price(2.5, 0.3), 0.4)
    )


def test_a_profit_boost_with_capped_extra_winnings() -> None:
    # The boost would add 22.50, but the promotion adds 10 at most.
    assert valuation.profit_boost(50.0, 2.5, 0.3, max_extra=10.0) == Position(50.0, 85.0, -50.0)
    assert valuation.profit_boost(10.0, 2.5, 0.3, max_extra=10.0) == Position(
        10.0, pytest.approx(19.5), -10.0
    )


def test_the_largest_stake_worth_boosting() -> None:
    assert valuation.largest_boosted_stake(2.5, 0.3, 50.0) == 50.0
    # Each dollar staked earns 0.45 extra, so the cap of 9 is reached at 20.
    assert valuation.largest_boosted_stake(2.5, 0.3, 50.0, max_extra=9.0) == pytest.approx(20.0)
    assert valuation.largest_boosted_stake(2.5, 0.3, 50.0, max_extra=90.0) == 50.0
    assert valuation.largest_boosted_stake(2.5, 0.0, 50.0, max_extra=9.0) == 50.0


def test_a_no_sweat_bet_gets_part_of_a_losing_stake_back() -> None:
    position = valuation.no_sweat(100.0, 3.0, 0.7)

    assert position == Position(100.0, 200.0, pytest.approx(-30.0))
    # The normal expected value, plus the refund's value times the chance of losing.
    assert position.expected_value(0.3) == pytest.approx(
        expected_value(100.0, 3.0, 0.3) + 0.7 * 70.0
    )
    assert valuation.no_sweat(100.0, 3.0, 1.0).profit_if_loses == 0.0
    with pytest.raises(ValueError, match="refund"):
        valuation.no_sweat(100.0, 3.0, -0.5)


def test_a_bet_and_get_adds_the_bonus_either_way() -> None:
    position = valuation.bet_and_get(5.0, 1.5, 105.0)

    assert position == Position(5.0, 107.5, 100.0)
    # The bonus, minus the expected loss on the qualifying bet.
    assert position.expected_value(0.6) == pytest.approx(105.0 + expected_value(5.0, 1.5, 0.6))


def test_a_bet_and_get_that_needs_a_win() -> None:
    position = valuation.bet_and_get(5.0, 1.5, 105.0, requires_win=True)

    assert position == Position(5.0, 107.5, -5.0)
    assert position.expected_value(0.6) == pytest.approx(0.6 * 107.5 - 0.4 * 5.0)


def test_a_deposit_match_costs_the_margin_on_its_wagering() -> None:
    position = valuation.deposit_match(100.0, 1000.0, 1.9)

    assert position == Position(1000.0, pytest.approx(1000.0), -900.0)
    # The bonus, minus the expected cost of the wagering: 5% of 1,000 here.
    assert position.expected_value(0.5) == pytest.approx(100.0 - 50.0)
    assert position.expected_value(1 / 1.9) == pytest.approx(100.0)


def test_parlay_price_and_chance() -> None:
    assert valuation.parlay_price([2.0, 1.5, 3.0]) == pytest.approx(9.0)
    assert valuation.parlay_probability([0.5, 0.6, 0.3]) == pytest.approx(0.09)
    with pytest.raises(ValueError, match="at least one leg"):
        valuation.parlay_price([])
    with pytest.raises(ValueError, match="at least one leg"):
        valuation.parlay_probability([])
    with pytest.raises(ValueError, match="price"):
        valuation.parlay_price([2.0, 1.0])
    with pytest.raises(ValueError, match="probability"):
        valuation.parlay_probability([0.5, 1.5])


def test_a_parlay_boost_has_to_beat_every_leg_s_margin() -> None:
    # Three legs at 1.9 that each win half the time: the parlay holds back 14%.
    prices, chances = [1.9, 1.9, 1.9], [0.5, 0.5, 0.5]
    price = 1.9**3

    small = valuation.parlay_boost(10.0, prices, chances, 0.1)
    large = valuation.parlay_boost(10.0, prices, chances, 0.25)
    capped = valuation.parlay_boost(10.0, prices, chances, 0.25, max_extra=5.0)

    assert small == pytest.approx(10.0 * (0.125 * (1 + (price - 1) * 1.1) - 1))
    assert small < 0 < large
    assert capped == pytest.approx(0.125 * (10.0 * (price - 1) + 5.0) - 0.875 * 10.0)
    with pytest.raises(ValueError, match="each leg"):
        valuation.parlay_boost(10.0, prices, [0.5, 0.5], 0.1)


def test_the_chance_that_exactly_one_leg_loses() -> None:
    assert valuation.one_leg_loses([0.5, 0.5]) == pytest.approx(0.5)
    assert valuation.one_leg_loses([0.9, 0.8, 0.5]) == pytest.approx(
        0.1 * 0.8 * 0.5 + 0.9 * 0.2 * 0.5 + 0.9 * 0.8 * 0.5
    )
    with pytest.raises(ValueError, match="probability"):
        valuation.one_leg_loses([0.9, -0.1])


def test_parlay_insurance_refunds_when_one_leg_loses() -> None:
    prices, chances = [2.0, 2.0], [0.48, 0.48]

    value = valuation.parlay_insurance(25.0, prices, chances, 0.7)

    wins = 0.48 * 0.48
    one_loses = 2 * 0.48 * 0.52
    assert value == pytest.approx(25.0 * (wins * 4.0 - 1.0) + one_loses * 0.7 * 25.0)
    assert valuation.parlay_insurance(25.0, prices, chances, 0.0) == pytest.approx(
        25.0 * (wins * 4.0 - 1.0)
    )


@pytest.mark.parametrize("amount", [-1.0, float("nan"), float("inf")])
def test_amounts_of_money_are_checked(amount: float) -> None:
    with pytest.raises(ValueError, match="amount of money"):
        valuation.bonus_bet(amount, 2.0)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.profit_boost(amount, 2.0, 0.3)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.profit_boost(10.0, 2.0, 0.3, max_extra=amount)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.largest_boosted_stake(2.0, 0.3, 10.0, max_extra=amount)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.deposit_match(amount, 100.0, 2.0)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.bet_and_get(5.0, 2.0, amount)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.parlay_insurance(amount, [2.0], [0.5], 0.7)


@pytest.mark.parametrize("price", [1.0, 0.5, float("nan")])
def test_prices_are_checked(price: float) -> None:
    with pytest.raises(ValueError, match="price"):
        valuation.bonus_bet(25.0, price)
    with pytest.raises(ValueError, match="price"):
        valuation.no_sweat(25.0, price, 0.7)
    with pytest.raises(ValueError, match="price"):
        valuation.bet_and_get(5.0, price, 100.0)
    with pytest.raises(ValueError, match="price"):
        valuation.deposit_match(100.0, 1000.0, price)
