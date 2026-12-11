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
from itertools import combinations, permutations, product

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
            for sport in promotion.sports
            for event in events.get(sport, ())
            if not event.started(now)
            and _in_games(promotion, event)
            and promotion.covers(event.kickoff)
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
    # A bet-and-get is the only kind left.
    return valuation.bet_and_get(
        promotion.stake, price, promotion.bonus_value, requires_win=promotion.requires_win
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

    A climb starts from one leg of each game, takes the best parlay of those, and swaps
    one leg for any other for as long as a swap helps. When no single swap helps it
    tries a pair: one leg for any other, and a second leg for another in its own game.
    The starting parlay can be outside the promotion's odds limits, so a swap helps
    first by bringing the price closer to the limits and only then by raising the
    expected value. A climb that ends outside the limits finds nothing.

    One climb can stop short of the best parlay, so there are three, and the best
    result wins. They start from the legs that give the least away to the book, which
    is where a small boost belongs, from the longest legs and from the shortest. This
    is still a search: it usually finds the best parlay, and can miss it.
    """
    allowed = [leg for options in by_game.values() for leg in options]
    found = [
        _climb(promotion, [max(options, key=start) for options in by_game.values()], allowed)
        for start in (_least_given_away, _longest, _shortest)
    ]
    inside = [candidate.option for candidate in found if candidate.outside == 0.0]
    return max(inside, key=lambda option: option.expected_value, default=None)


def _least_given_away(leg: Leg) -> float:
    return leg.fair_return


def _longest(leg: Leg) -> float:
    return leg.price


def _shortest(leg: Leg) -> float:
    return -leg.price


def _climb(
    promotion: ParlayBoost | ParlayInsurance, starts: Sequence[Leg], allowed: Sequence[Leg]
) -> _Candidate:
    """The parlay a climb from these legs, one from each game, ends on."""
    pool = sorted(starts, key=lambda leg: -leg.fair_return)[: max(PARLAY_POOL, promotion.legs)]
    best = max(
        (_candidate(promotion, legs) for legs in combinations(pool, promotion.legs)),
        key=_rank,
    )
    while True:
        better = _better_by_one_swap(promotion, best, allowed) or _better_by_two_swaps(
            promotion, best, allowed
        )
        if better is None:
            return best
        best = better


def _best_of(
    promotion: ParlayBoost | ParlayInsurance, parlays: Iterable[Sequence[Leg]]
) -> Option | None:
    best: Option | None = None
    for legs in parlays:
        option = _parlay(promotion, legs)
        if option is not None and (best is None or option.expected_value > best.expected_value):
            best = option
    return best


@dataclass(frozen=True)
class _Candidate:
    """A parlay the search is looking at, which may be outside the promotion's odds limits."""

    option: Option
    # How far the parlay's price is outside the limits, as a ratio in logs. Zero is inside.
    outside: float


def _rank(candidate: _Candidate) -> tuple[float, float]:
    """Closer to the odds limits is better, and then a higher expected value."""
    return (-candidate.outside, candidate.option.expected_value)


def _better_by_one_swap(
    promotion: ParlayBoost | ParlayInsurance, current: _Candidate, allowed: Sequence[Leg]
) -> _Candidate | None:
    """The best parlay that differs from `current` in one leg, if any beats it."""
    best: _Candidate | None = None
    legs = current.option.legs
    for index in range(len(legs)):
        others = legs[:index] + legs[index + 1 :]
        taken = {leg.event.event_id for leg in others}
        for leg in allowed:
            if leg.event.event_id in taken:
                continue
            candidate = _candidate(promotion, (*others, leg))
            if _rank(candidate) > _rank(best or current):
                best = candidate
    return best


def _better_by_two_swaps(
    promotion: ParlayBoost | ParlayInsurance, current: _Candidate, allowed: Sequence[Leg]
) -> _Candidate | None:
    """The best parlay that swaps one leg for any other and a second within its own game.

    At the edge of the odds limits, a longer leg is only allowed if another gets shorter,
    which no single swap can do.
    """
    best: _Candidate | None = None
    legs = current.option.legs
    for first, second in permutations(range(len(legs)), 2):
        others = tuple(leg for index, leg in enumerate(legs) if index not in (first, second))
        taken = {leg.event.event_id for leg in others}
        same_game = [leg for leg in allowed if leg.event.event_id == legs[second].event.event_id]
        taken.add(legs[second].event.event_id)
        for leg in allowed:
            if leg.event.event_id in taken:
                continue
            for other in same_game:
                candidate = _candidate(promotion, (*others, leg, other))
                if _rank(candidate) > _rank(best or current):
                    best = candidate
    return best


def _candidate(promotion: ParlayBoost | ParlayInsurance, legs: Sequence[Leg]) -> _Candidate:
    prices = [leg.price for leg in legs]
    stake, value = _parlay_value(promotion, prices, [leg.probability for leg in legs])
    option = Option(tuple(sorted(legs, key=_order)), stake, value)
    return _Candidate(option, _outside(promotion, valuation.parlay_price(prices)))


def _outside(promotion: ParlayBoost | ParlayInsurance, price: float) -> float:
    low, high = promotion.min_price, promotion.max_price
    if low is not None and price < low:
        return math.log(low / price)
    if high is not None and price > high:
        return math.log(price / high)
    return 0.0


def _parlay(promotion: ParlayBoost | ParlayInsurance, legs: Sequence[Leg]) -> Option | None:
    """The parlay of these legs, unless its price is outside the promotion's odds limits."""
    candidate = _candidate(promotion, legs)
    return candidate.option if candidate.outside == 0.0 else None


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
