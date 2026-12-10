"""The best current use of each promotion: which bet, how much, and what it is worth.

Every outcome the promotion's book prices, inside the promotion's limits, is a candidate.
Each is valued with its fair chance, which is the consensus of the books read. The
recommendation is the candidate with the highest expected value, and, where the owner's
other book prices the opposite side, the candidate that locks in the most with a hedge
there. The two can be different bets.

Bets are only ever recommended at the owner's two books. The tool recommends and the
owner places every bet by hand.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations, product

from sports_tools.odds.consensus import FairChance, Selection, fair_chances, opposite, selection
from sports_tools.odds.maths import Hedge, MarginMethod
from sports_tools.odds.models import Event, Market, Outcome
from sports_tools.promos import valuation
from sports_tools.promos.models import (
    AnyPromotion,
    BetAndGet,
    BonusBet,
    DepositMatch,
    NoSweat,
    ParlayBoost,
    ParlayInsurance,
    ProfitBoost,
)
from sports_tools.promos.valuation import Position

# Every parlay is tried when there are no more than this many, which takes about a second.
MAX_PARLAYS_TRIED = 150_000

# Past that, a search starts from this many games at most: the ones whose best leg gives
# the least away. Twelve games make 924 parlays of six legs.
PARLAY_POOL = 12


@dataclass(frozen=True)
class Leg:
    """One outcome at one book, with its price and its fair chance."""

    event: Event
    book: str
    market: str
    outcome: Outcome
    # When the provider last saw the price at the book.
    updated: datetime
    chance: FairChance

    @property
    def price(self) -> float:
        return self.outcome.price

    @property
    def probability(self) -> float:
        return self.chance.probability

    @property
    def fair_return(self) -> float:
        """What a dollar staked returns on average: 1 at a fair price, less at most."""
        return self.probability * self.price


@dataclass(frozen=True)
class Option:
    """One way to use a promotion."""

    # One bet, or the legs of a parlay.
    legs: tuple[Leg, ...]
    # The cash to stake, or the face value of a bonus bet.
    stake: float
    # The expected profit in dollars, with the hedge counted in when there is one.
    expected_value: float
    # The bet on the other side at the owner's other book, and the profit either way.
    hedge_leg: Leg | None = None
    hedge: Hedge | None = None


@dataclass(frozen=True)
class Recommendation:
    """The best use of a promotion at current prices, with and without a hedge.

    `unhedged` is None when no current market fits the promotion's limits. `hedged` is
    None as well when the other book prices no opposite side, and for parlays.
    """

    promotion: AnyPromotion
    unhedged: Option | None = None
    hedged: Option | None = None

    @property
    def worth_using(self) -> bool:
        return self.unhedged is not None and self.unhedged.expected_value > 0.0


def recommend(
    promotions: Iterable[AnyPromotion],
    events: Mapping[str, Sequence[Event]],
    now: datetime,
    method: MarginMethod = "power",
) -> list[Recommendation]:
    """A recommendation for each promotion still active at `now`, in the order given.

    `events` holds the games of each sport, with prices, keyed by the sport's name.
    Games that have kicked off are left out, because their prices are in-play prices.
    """
    recommendations = []
    for promotion in promotions:
        if not promotion.active(now):
            continue
        games = [
            event
            for event in events.get(promotion.sport, ())
            if not event.started(now) and _in_games(promotion, event)
        ]
        chances = fair_chances(games, method)
        legs = _legs(promotion, games, chances)
        if isinstance(promotion, ParlayBoost | ParlayInsurance):
            recommendations.append(Recommendation(promotion, _best_parlay(promotion, legs)))
        else:
            recommendations.append(_best_single(promotion, legs))
    return recommendations


def position(
    promotion: BonusBet | ProfitBoost | NoSweat | DepositMatch | BetAndGet, price: float
) -> Position:
    """The promotion played with one bet at `price`."""
    match promotion:
        case BonusBet():
            return valuation.bonus_bet(promotion.amount, price)
        case ProfitBoost():
            boost = promotion.boost / 100.0
            stake = valuation.largest_boosted_stake(
                price, boost, promotion.max_stake, promotion.max_extra
            )
            return valuation.profit_boost(stake, price, boost, promotion.max_extra)
        case NoSweat():
            return valuation.no_sweat(promotion.max_stake, price, promotion.refund_value)
        case DepositMatch():
            return valuation.deposit_match(promotion.amount, promotion.required_wagering, price)
        case _:  # a bet-and-get, the only kind left
            return valuation.bet_and_get(
                promotion.stake,
                price,
                promotion.bonus_value,
                requires_win=promotion.requires_win,
            )


def _in_games(promotion: AnyPromotion, event: Event) -> bool:
    if not promotion.games:
        return True
    teams = f"{event.away_team or ''} {event.home_team or ''}".casefold()
    return any(game.casefold() in teams for game in promotion.games)


def _legs(
    promotion: AnyPromotion, games: Sequence[Event], chances: Mapping[Selection, FairChance]
) -> list[Leg]:
    """Every outcome the promotion's book prices that has a fair chance, in a fixed order."""
    legs = []
    for event in games:
        book = event.book(promotion.book)
        markets = (
            [market for market in book.markets if market.key in promotion.markets] if book else []
        )
        for market in markets:
            for outcome in market.outcomes:
                chance = chances.get(selection(event, market, outcome))
                if chance is not None:
                    legs.append(
                        Leg(event, promotion.book, market.key, outcome, market.updated, chance)
                    )
    return sorted(legs, key=_order)


def _order(leg: Leg) -> tuple[datetime, str, str, str, float]:
    outcome = leg.outcome
    return (leg.event.kickoff, leg.event.event_id, leg.market, outcome.name, outcome.point or 0.0)


def _best_single(
    promotion: BonusBet | ProfitBoost | NoSweat | DepositMatch | BetAndGet,
    legs: Sequence[Leg],
) -> Recommendation:
    unhedged: Option | None = None
    hedged: Option | None = None
    for leg in legs:
        if not promotion.accepts(leg.price):
            continue
        played = position(promotion, leg.price)
        value = played.expected_value(leg.probability)
        if unhedged is None or value > unhedged.expected_value:
            unhedged = Option((leg,), played.stake, value)
        hedge_leg = _hedge_leg(promotion, leg)
        if hedge_leg is None:
            continue
        hedge = played.hedge(hedge_leg.price)
        if hedged is None or hedged.hedge is None or hedge.guaranteed > hedged.hedge.guaranteed:
            both = (
                leg.probability * hedge.profit_if_bet_wins
                + (1.0 - leg.probability) * hedge.profit_if_hedge_wins
            )
            hedged = Option((leg,), played.stake, both, hedge_leg, hedge)
    return Recommendation(promotion, unhedged, hedged)


def _hedge_leg(promotion: AnyPromotion, leg: Leg) -> Leg | None:
    """The opposite side of `leg` at the owner's other book, if it prices the same line."""
    event = leg.event
    own_market = _market(event, promotion.book, leg.market)
    other_market = _market(event, promotion.other_book, leg.market)
    if own_market is None or other_market is None:
        return None
    wanted = opposite(own_market, leg.outcome)
    if wanted is None:
        return None
    for outcome in other_market.outcomes:
        if (outcome.name, outcome.point, outcome.description) == (
            wanted.name,
            wanted.point,
            wanted.description,
        ):
            # The two sides cover every result, so the hedge wins when the bet loses.
            chance = FairChance(1.0 - leg.probability, leg.chance.books)
            return Leg(
                event, promotion.other_book, leg.market, outcome, other_market.updated, chance
            )
    return None


def _market(event: Event, book_key: str, market_key: str) -> Market | None:
    book = event.book(book_key)
    return book.market(market_key) if book else None


def _best_parlay(promotion: ParlayBoost | ParlayInsurance, legs: Sequence[Leg]) -> Option | None:
    """The best parlay with one leg from each of its games.

    Legs from one game move together, so a same-game parlay cannot be priced from their
    separate chances. Every parlay is tried when there are few enough to try, which
    covers a parlay of two or three legs on a full slate. Beyond that the result is a
    search and not a proof: see `_search`.
    """
    floor = promotion.min_leg_price
    by_game: dict[str, list[Leg]] = {}
    for leg in legs:
        if floor is None or leg.price >= floor:
            by_game.setdefault(leg.event.event_id, []).append(leg)
    if len(by_game) < promotion.legs:
        return None
    most = max(len(options) for options in by_game.values())
    if math.comb(len(by_game), promotion.legs) * most**promotion.legs <= MAX_PARLAYS_TRIED:
        return _best_of(
            promotion,
            (
                parlay
                for games in combinations(by_game.values(), promotion.legs)
                for parlay in product(*games)
            ),
        )
    return _search(promotion, by_game)


def _search(
    promotion: ParlayBoost | ParlayInsurance, by_game: Mapping[str, Sequence[Leg]]
) -> Option | None:
    """A good parlay, found without trying them all.

    It starts from the leg of each game that gives the least away to the book, and takes
    the best parlay of those. Then it swaps one leg at a time for any other leg, for as
    long as a swap raises the expected value: a large boost is often worth more on
    longer legs.
    """
    starts = [max(options, key=lambda leg: leg.fair_return) for options in by_game.values()]
    pool = sorted(starts, key=lambda leg: -leg.fair_return)[:PARLAY_POOL]
    best = _best_of(promotion, combinations(pool, promotion.legs))
    allowed = [leg for options in by_game.values() for leg in options]
    while best is not None:
        better = _better_by_one_swap(promotion, best, allowed)
        if better is None:
            break
        best = better
    return best


def _best_of(
    promotion: ParlayBoost | ParlayInsurance, parlays: Iterable[Sequence[Leg]]
) -> Option | None:
    best: Option | None = None
    for legs in parlays:
        option = _parlay(promotion, legs)
        if option is not None and (best is None or option.expected_value > best.expected_value):
            best = option
    return best


def _better_by_one_swap(
    promotion: ParlayBoost | ParlayInsurance, current: Option, allowed: Sequence[Leg]
) -> Option | None:
    """The best parlay that differs from `current` in one leg, if any beats it."""
    best: Option | None = None
    for index in range(len(current.legs)):
        others = current.legs[:index] + current.legs[index + 1 :]
        taken = {leg.event.event_id for leg in others}
        for leg in allowed:
            if leg.event.event_id in taken:
                continue
            option = _parlay(promotion, (*others, leg))
            if option is not None and option.expected_value > (best or current).expected_value:
                best = option
    return best


def _parlay(promotion: ParlayBoost | ParlayInsurance, legs: Sequence[Leg]) -> Option | None:
    """The parlay of these legs, unless its price is outside the promotion's odds limits."""
    prices = [leg.price for leg in legs]
    if not promotion.accepts(valuation.parlay_price(prices)):
        return None
    stake, value = _parlay_value(promotion, prices, [leg.probability for leg in legs])
    return Option(tuple(sorted(legs, key=_order)), stake, value)


def _parlay_value(
    promotion: ParlayBoost | ParlayInsurance, prices: Sequence[float], chances: Sequence[float]
) -> tuple[float, float]:
    """The stake for a parlay and its expected value."""
    if isinstance(promotion, ParlayInsurance):
        stake = promotion.max_stake
        return stake, valuation.parlay_insurance(stake, prices, chances, promotion.refund_value)
    boost = promotion.boost / 100.0
    stake = valuation.largest_boosted_stake(
        valuation.parlay_price(prices), boost, promotion.max_stake, promotion.max_extra
    )
    return stake, valuation.parlay_boost(stake, prices, chances, boost, promotion.max_extra)
