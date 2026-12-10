"""What each kind of promotion is worth, as arithmetic on prices and chances.

A price is decimal odds, as in `sports_tools.odds.maths`. Every function is pure: none
knows about a sportsbook, a game or where a price came from. ROADMAP.md, Phase 5, has the
table these valuations follow.

A promotion played with one bet comes down to a `Position`: the profit if the bet wins
and the profit if it loses, with the promotion's own value counted in. Its expected value
and its hedge follow from those two figures, whatever the promotion.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from sports_tools.odds.maths import Hedge

CENTS = 2


@dataclass(frozen=True)
class Position:
    """A promotion's bet: what is staked, and the profit either way before any hedge."""

    # The cash staked, or the face value of a bonus bet.
    stake: float
    profit_if_wins: float
    profit_if_loses: float

    def expected_value(self, probability: float) -> float:
        """The expected profit, given the bet's fair chance of winning."""
        _check_probability(probability)
        return probability * self.profit_if_wins + (1.0 - probability) * self.profit_if_loses

    def hedge(self, hedge_price: float) -> Hedge:
        """The cash bet on the other side that leaves the same profit either way.

        Sportsbooks take stakes in cents, so the stake is rounded and the two profits can
        differ by a few cents.
        """
        _check_price(hedge_price)
        stake = round((self.profit_if_wins - self.profit_if_loses) / hedge_price, CENTS)
        return Hedge(
            stake=stake,
            profit_if_bet_wins=self.profit_if_wins - stake,
            profit_if_hedge_wins=self.profit_if_loses + stake * (hedge_price - 1.0),
        )


def bonus_bet(amount: float, price: float) -> Position:
    """A bonus bet: it costs nothing, and a win pays the profit without the stake.

    Its expected value is the share of the face value it converts to cash, which rises
    with the price.
    """
    _check_amount(amount)
    _check_price(price)
    return Position(amount, amount * (price - 1.0), 0.0)


def boosted_price(price: float, boost: float) -> float:
    """The price once a boost is added to the profit: 0.3 is a 30% profit boost."""
    _check_price(price)
    _check_share(boost, "a boost")
    return 1.0 + (price - 1.0) * (1.0 + boost)


def largest_boosted_stake(
    price: float, boost: float, max_stake: float, max_extra: float | None = None
) -> float:
    """The largest stake a boost is worth using on.

    A boost often caps the extra winnings. Past the stake that reaches the cap, every
    further dollar is an ordinary bet at the book's price. The stake is in whole cents.
    """
    _check_amount(max_stake)
    if max_extra is None:
        return max_stake
    _check_amount(max_extra)
    extra_per_dollar = boosted_price(price, boost) - price
    if extra_per_dollar <= 0.0:
        return max_stake
    return min(max_stake, round(max_extra / extra_per_dollar, CENTS))


def profit_boost(
    stake: float, price: float, boost: float, max_extra: float | None = None
) -> Position:
    """A cash bet whose winnings are raised by `boost`, up to `max_extra` dollars more."""
    _check_amount(stake)
    extra = stake * (boosted_price(price, boost) - price)
    if max_extra is not None:
        _check_amount(max_extra)
        extra = min(extra, max_extra)
    return Position(stake, stake * (price - 1.0) + extra, -stake)


def no_sweat(stake: float, price: float, refund_value: float) -> Position:
    """A cash bet that is refunded if it loses.

    `refund_value` is what the refund is worth for each dollar staked: 1 for a full
    refund in cash, and less for a refund in bonus bets, which convert to cash at a
    discount.
    """
    _check_amount(stake)
    _check_price(price)
    _check_share(refund_value, "a refund's value")
    return Position(stake, stake * (price - 1.0), stake * (refund_value - 1.0))


def bet_and_get(
    stake: float, price: float, bonus_value: float, *, requires_win: bool = False
) -> Position:
    """A qualifying cash bet that earns a bonus worth `bonus_value` dollars in cash.

    Most pay the bonus whatever the result. `requires_win` is the kind that pays it only
    if the qualifying bet wins.
    """
    _check_amount(stake)
    _check_amount(bonus_value)
    _check_price(price)
    return Position(
        stake,
        stake * (price - 1.0) + bonus_value,
        -stake + (0.0 if requires_win else bonus_value),
    )


def deposit_match(bonus: float, wagering: float, price: float) -> Position:
    """A bonus that is released once `wagering` dollars have been bet.

    The wagering is treated as one bet at `price`. Spread over several bets at prices
    like it, the expected cost is the same and the swings are smaller.
    """
    _check_amount(bonus)
    _check_amount(wagering)
    _check_price(price)
    return Position(wagering, wagering * (price - 1.0) + bonus, bonus - wagering)


def parlay_price(prices: Sequence[float]) -> float:
    """The price of a parlay: the product of its legs' prices."""
    if not prices:
        raise ValueError("a parlay has at least one leg")
    for price in prices:
        _check_price(price)
    return math.prod(prices)


def parlay_probability(probabilities: Sequence[float]) -> float:
    """The chance that every leg wins, treating the legs as independent.

    Legs from different games are close to independent. Legs from the same game are not,
    so this does not price a same-game parlay.
    """
    if not probabilities:
        raise ValueError("a parlay has at least one leg")
    for probability in probabilities:
        _check_probability(probability)
    return math.prod(probabilities)


def parlay_boost(
    stake: float,
    prices: Sequence[float],
    probabilities: Sequence[float],
    boost: float,
    max_extra: float | None = None,
) -> float:
    """The expected profit of a boosted parlay.

    A parlay carries every leg's margin, so the boost has to be larger than the margins
    together before the bet is worth making. Often it is not.
    """
    _check_legs(prices, probabilities)
    position = profit_boost(stake, parlay_price(prices), boost, max_extra)
    return position.expected_value(parlay_probability(probabilities))


def one_leg_loses(probabilities: Sequence[float]) -> float:
    """The chance that exactly one leg of a parlay loses, treating the legs as independent."""
    chances = tuple(probabilities)
    for probability in chances:
        _check_probability(probability)
    return sum(
        (1.0 - probability) * math.prod(chances[:index] + chances[index + 1 :])
        for index, probability in enumerate(chances)
    )


def parlay_insurance(
    stake: float, prices: Sequence[float], probabilities: Sequence[float], refund_value: float
) -> float:
    """The expected profit of a parlay that is refunded when exactly one leg loses.

    `refund_value` is what the refund is worth for each dollar staked, as in `no_sweat`.
    """
    _check_amount(stake)
    _check_legs(prices, probabilities)
    _check_share(refund_value, "a refund's value")
    wins = parlay_probability(probabilities)
    return stake * (wins * parlay_price(prices) - 1.0 + one_leg_loses(probabilities) * refund_value)


def _check_legs(prices: Sequence[float], probabilities: Sequence[float]) -> None:
    if len(prices) != len(probabilities):
        raise ValueError("a parlay needs one price and one chance for each leg")


def _check_price(price: float) -> None:
    if not math.isfinite(price) or price <= 1.0:
        raise ValueError(f"a decimal price is above 1, not {price!r}")


def _check_probability(probability: float) -> None:
    if not 0.0 <= probability <= 1.0:
        raise ValueError(f"a probability is between 0 and 1, not {probability!r}")


def _check_amount(amount: float) -> None:
    if not math.isfinite(amount) or amount < 0.0:
        raise ValueError(f"an amount of money is zero or more, not {amount!r}")


def _check_share(share: float, what: str) -> None:
    if not math.isfinite(share) or share < 0.0:
        raise ValueError(f"{what} is zero or more, not {share!r}")
