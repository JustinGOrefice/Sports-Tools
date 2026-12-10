"""Odds arithmetic: price conversion, fair prices, expected value, hedges, arbitrage and Kelly.

A price is decimal odds throughout: what one unit staked returns when the bet wins, stake
included, so 2.5 pays 1.5 in profit. American odds are converted on the way in and out.

Every function is pure. None of them knows about a sportsbook, a promotion or a bankroll
rule, and a fair price is only as good as the prices it is worked out from.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

# The decimal price of an even-money bet, which is +100 in American odds.
EVEN_MONEY = 2.0

# American odds are never between -100 and +100.
MIN_AMERICAN = 100.0

# A market has two sides or more.
MIN_OUTCOMES = 2

# How to share a bookmaker's margin out between the outcomes when removing it.
MarginMethod = Literal["multiplicative", "power"]

# How closely the power method's exponent is found, relative to its size.
_POWER_TOLERANCE = 1e-12


def decimal_from_american(american: float) -> float:
    """The decimal price for American odds: +150 is 2.5 and -200 is 1.5."""
    if not math.isfinite(american) or abs(american) < MIN_AMERICAN:
        raise ValueError(f"American odds are at least +100 or at most -100, not {american!r}")
    if american > 0:
        return 1.0 + american / 100.0
    return 1.0 + 100.0 / -american


def american_from_decimal(price: float) -> int:
    """The American odds for a decimal price, to the nearest whole number."""
    _check_price(price)
    if price >= EVEN_MONEY:
        return round((price - 1.0) * 100.0)
    return round(-100.0 / (price - 1.0))


def implied_probability(price: float) -> float:
    """The chance of winning at which a bet at this price breaks even.

    A bookmaker's prices imply chances that add up to more than 1. The excess is its
    margin, which `fair_probabilities` removes.
    """
    _check_price(price)
    return 1.0 / price


def price_from_probability(probability: float) -> float:
    """The price at which a bet with this chance of winning breaks even."""
    _check_probability(probability)
    if probability == 0.0:
        raise ValueError("an outcome that cannot happen has no price")
    return 1.0 / probability


def overround(prices: Sequence[float]) -> float:
    """The bookmaker's margin on a market: how far its implied chances exceed 1.

    `prices` holds one price for every outcome of the market. A negative result means
    the prices, usually the best from several books, leave room for an arbitrage.
    """
    return sum(_implied(prices)) - 1.0


def fair_probabilities(
    prices: Sequence[float], method: MarginMethod = "multiplicative"
) -> tuple[float, ...]:
    """Each outcome's chance with the bookmaker's margin removed, adding up to 1.

    `prices` holds one price for every outcome of the market, such as both sides of a
    spread. `multiplicative` scales every implied chance by the same factor. `power`
    raises each to the same exponent, which takes more of the margin from the longer
    prices: bookmakers tend to put more of it there, so this is usually closer for
    markets with a clear favourite. Both are estimates of what the bookmaker believes.
    """
    implied = _implied(prices)
    if method == "multiplicative":
        total = sum(implied)
        return tuple(chance / total for chance in implied)
    if method == "power":
        exponent = _power_exponent(implied)
        raised = [math.pow(chance, exponent) for chance in implied]
        total = sum(raised)
        return tuple(chance / total for chance in raised)
    raise ValueError(f"unknown way to remove the margin: {method!r}")


def fair_prices(
    prices: Sequence[float], method: MarginMethod = "multiplicative"
) -> tuple[float, ...]:
    """Each outcome's price with the bookmaker's margin removed."""
    return tuple(1.0 / chance for chance in fair_probabilities(prices, method))


def edge(price: float, probability: float) -> float:
    """The expected profit for each unit staked: 0.05 is a 5% edge, and most are negative."""
    _check_price(price)
    _check_probability(probability)
    return probability * price - 1.0


def expected_value(
    stake: float, price: float, probability: float, *, stake_returned: bool = True
) -> float:
    """The expected profit of a bet, in the units of the stake.

    `stake_returned=False` is a bonus bet: it costs nothing to place, and a win pays the
    profit without the stake.
    """
    _check_stake(stake)
    _check_price(price)
    _check_probability(probability)
    if stake_returned:
        return stake * (probability * price - 1.0)
    return stake * probability * (price - 1.0)


@dataclass(frozen=True)
class Hedge:
    """A bet on the other side of an earlier bet, and the profit either way."""

    stake: float
    profit_if_bet_wins: float
    profit_if_hedge_wins: float

    @property
    def guaranteed(self) -> float:
        """The profit whichever side wins. It is negative when the hedge locks in a loss."""
        return min(self.profit_if_bet_wins, self.profit_if_hedge_wins)


def hedge_at(
    stake: float,
    price: float,
    hedge_stake: float,
    hedge_price: float,
    *,
    stake_returned: bool = True,
) -> Hedge:
    """The profit either way when `hedge_stake` is bet on the other side at `hedge_price`.

    The two bets must cover every result between them, as the two sides of a moneyline
    do. `stake_returned=False` makes the first bet a bonus bet, which costs nothing and
    pays only its profit. The hedge is always a cash bet.
    """
    _check_stake(stake)
    _check_stake(hedge_stake)
    _check_price(price)
    _check_price(hedge_price)
    cost = stake if stake_returned else 0.0
    payout = stake * price if stake_returned else stake * (price - 1.0)
    return Hedge(
        stake=hedge_stake,
        profit_if_bet_wins=payout - cost - hedge_stake,
        profit_if_hedge_wins=hedge_stake * hedge_price - hedge_stake - cost,
    )


def equal_profit_hedge(
    stake: float, price: float, hedge_price: float, *, stake_returned: bool = True
) -> Hedge:
    """The hedge that leaves the same profit whichever side wins.

    For a bonus bet (`stake_returned=False`) that profit is the cash the bonus converts
    to. Sportsbooks take stakes in cents, so pass the rounded stake to `hedge_at` for the
    exact figures.
    """
    _check_stake(stake)
    _check_price(price)
    _check_price(hedge_price)
    payout = stake * price if stake_returned else stake * (price - 1.0)
    return hedge_at(stake, price, payout / hedge_price, hedge_price, stake_returned=stake_returned)


@dataclass(frozen=True)
class Arbitrage:
    """Stakes that return the same amount whichever outcome wins."""

    # One stake for each outcome, in the order the prices were given.
    stakes: tuple[float, ...]
    profit: float

    @property
    def exists(self) -> bool:
        """Whether covering every outcome makes money. Usually it costs money."""
        return self.profit > 0.0


def arbitrage(prices: Sequence[float], total_stake: float) -> Arbitrage:
    """Split `total_stake` across every outcome so that each returns the same amount.

    `prices` holds the best price for each outcome of one market, and they may come from
    different books. The profit is positive only when the implied chances add up to less
    than 1. Prices move and stakes are limited, so an arbitrage seen is not one placed.
    """
    _check_stake(total_stake)
    implied = _implied(prices)
    payout = total_stake / sum(implied)
    return Arbitrage(
        stakes=tuple(payout * chance for chance in implied), profit=payout - total_stake
    )


def kelly_fraction(price: float, probability: float) -> float:
    """The share of a bankroll the Kelly criterion stakes: the edge over the profit odds.

    It is 0 for a bet with no edge. Full Kelly assumes the probability is exactly right,
    which an estimate never is, so stake a fraction of it.
    """
    return max(edge(price, probability) / (price - 1.0), 0.0)


def kelly_stake(
    bankroll: float,
    price: float,
    probability: float,
    *,
    fraction: float = 1.0,
    max_stake: float | None = None,
) -> float:
    """The stake for a bet: `fraction` of the Kelly amount, never more than `max_stake`."""
    _check_stake(bankroll)
    if not 0.0 < fraction <= 1.0:
        raise ValueError(f"the Kelly fraction is above 0 and at most 1, not {fraction!r}")
    if max_stake is not None:
        _check_stake(max_stake)
    stake = bankroll * fraction * kelly_fraction(price, probability)
    return stake if max_stake is None else min(stake, max_stake)


def _implied(prices: Sequence[float]) -> list[float]:
    """The implied chance of each outcome of a market, which has at least two."""
    if len(prices) < MIN_OUTCOMES:
        raise ValueError("a market has a price for each of at least two outcomes")
    return [implied_probability(price) for price in prices]


def _power_exponent(implied: Sequence[float]) -> float:
    """The exponent that makes the implied chances add up to 1, found by bisection.

    The sum falls as the exponent rises, from the number of outcomes at 0 towards 0.
    """

    def excess(exponent: float) -> float:
        return sum(math.pow(chance, exponent) for chance in implied) - 1.0

    low, high = 0.0, 1.0
    while excess(high) > 0.0:
        low, high = high, high * 2.0
    while high - low > _POWER_TOLERANCE * high:
        middle = (low + high) / 2.0
        if excess(middle) > 0.0:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


def _check_price(price: float) -> None:
    if not math.isfinite(price) or price <= 1.0:
        raise ValueError(f"a decimal price is above 1, not {price!r}")


def _check_probability(probability: float) -> None:
    if not 0.0 <= probability <= 1.0:
        raise ValueError(f"a probability is between 0 and 1, not {probability!r}")


def _check_stake(amount: float) -> None:
    if not math.isfinite(amount) or amount < 0.0:
        raise ValueError(f"an amount of money is zero or more, not {amount!r}")
