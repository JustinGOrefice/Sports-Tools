"""The bets priced better than fair value at the owner's books, and a stake for each.

The fair chance of an outcome is the consensus of the books that price its line, with each
book's margin removed: the same figure the promotions use. A price at FanDuel or
DraftKings that pays more than that chance warrants has a positive expected value, which
is its edge. Most prices have none, so a short or empty list is the normal result, and
every edge found is a small estimate that rests on the other books being right.

A stake is a fraction of the Kelly amount, held to the limits it is given. The limits are
plain figures here. The bankroll rules that set them belong to the bet log.

Bets are only ever listed at the owner's two books. The tool lists and the owner places
every bet by hand.
"""

import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

from sports_tools.odds.consensus import (
    TRUSTED_BOOKS,
    FairChance,
    Selection,
    fair_chances,
    selection,
)
from sports_tools.odds.maths import (
    MarginMethod,
    edge,
    kelly_fraction,
    kelly_stake,
    price_from_probability,
)
from sports_tools.odds.models import OWNER_BOOKS, Event
from sports_tools.promos.optimizer import Leg

# The smallest edge worth listing. Below it an edge is lost in the error of the estimate.
DEFAULT_MIN_EDGE = 0.01

# A line counts only when this many books price it. Fewer make a consensus of the owner's
# book and one or two others, which says little about the market.
DEFAULT_MIN_BOOKS = TRUSTED_BOOKS

# The share of the Kelly amount to stake. Full Kelly assumes the fair chance is exactly
# right, and a quarter of it gives up little growth for far smaller swings when it is not.
DEFAULT_KELLY_FRACTION = 0.25

# The maximum stake when only a budget is given, as a share of the budget.
DEFAULT_MAX_STAKE_SHARE = 0.02

# An edge this large is rarely real. It usually means one book's price is out of date.
SUSPECT_EDGE = 0.05

# What held a stake below the fraction of the Kelly amount.
Limit = Literal["max_stake", "game", "budget", "loss_limit"]


@dataclass(frozen=True)
class StakeLimits:
    """The bankroll rules a stake is held to, in dollars.

    `budget` is the money set aside for betting, which the Kelly amount is a share of and
    which the stakes of one list never add up to more than. `max_stake` is the most to
    put on one bet, and on one game. `loss_room` is what a loss limit still allows to be
    lost, which the stakes of one list never add up to more than either; it is None when
    there is no loss limit. `on_games` is the owner's own money already on open bets, by
    the odds provider's id for each game, which counts toward that game's maximum stake.
    `smart_bets/rules.py` builds one of these from the bankroll rules of the bet log;
    nothing here reads a file or a setting.
    """

    budget: float
    max_stake: float
    loss_room: float | None = None
    on_games: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        amounts = [("budget", self.budget), ("maximum stake", self.max_stake)]
        if self.loss_room is not None:
            amounts.append(("room before a loss limit", self.loss_room))
        for name, amount in amounts:
            if not math.isfinite(amount) or amount <= 0.0:
                raise ValueError(f"a {name} is an amount above zero, not {amount!r}")
        for game, amount in self.on_games.items():
            if not math.isfinite(amount) or amount < 0.0:
                raise ValueError(f"the money on game {game} is zero or more, not {amount!r}")

    @classmethod
    def for_budget(cls, budget: float, max_stake: float | None = None) -> StakeLimits:
        """The limits for a budget, with the default maximum stake when none is given."""
        return cls(budget, budget * DEFAULT_MAX_STAKE_SHARE if max_stake is None else max_stake)

    def on_game(self, game: str) -> float:
        """The owner's own money already on open bets on a game."""
        return self.on_games.get(game, 0.0)


@dataclass(frozen=True)
class Stake:
    """What to put on a bet, in dollars."""

    # The stake, rounded down to the cent. Zero when a limit leaves nothing for the bet.
    amount: float
    # The fraction of the Kelly amount, before any limit.
    wanted: float
    # The limit that held the stake below `wanted`, if one did.
    held_by: Limit | None = None


@dataclass(frozen=True)
class SmartBet:
    """A price at one of the owner's books that beats the fair price."""

    leg: Leg
    # The same bet at the owner's other book, when it prices the same line. Its price is
    # no better than the leg's.
    other: Leg | None = None
    # None until `size_stakes` has been given the limits.
    stake: Stake | None = None

    @property
    def edge(self) -> float:
        """The expected profit for each dollar staked, if the fair chance is right."""
        return edge(self.leg.price, self.leg.probability)

    @property
    def fair_price(self) -> float:
        """The price at which the bet would break even."""
        return price_from_probability(self.leg.probability)

    @property
    def kelly(self) -> float:
        """The share of a bankroll that full Kelly stakes on the bet."""
        return kelly_fraction(self.leg.price, self.leg.probability)

    @property
    def suspect(self) -> bool:
        """Whether the edge is large enough to doubt the prices it comes from."""
        return self.edge >= SUSPECT_EDGE


def find_bets(
    events: Iterable[Event],
    now: datetime,
    *,
    min_edge: float = DEFAULT_MIN_EDGE,
    min_books: int = DEFAULT_MIN_BOOKS,
    method: MarginMethod = "power",
) -> list[SmartBet]:
    """Every bet at the owner's books with an edge of `min_edge` or more, largest first.

    Games that have kicked off are left out, because their prices are in-play prices. An
    outcome both books price on the same line is listed once, at the better price. The
    fair chance is the consensus of every book read, the owner's two included, so a price
    has to beat an average that it is itself part of.
    """
    if not math.isfinite(min_edge) or min_edge < 0.0:
        raise ValueError(f"the smallest edge to list is zero or more, not {min_edge!r}")
    games = [event for event in events if not event.started(now)]
    chances = fair_chances(games, method)
    offered: dict[Selection, list[Leg]] = {}
    for chosen, leg in _owner_legs(games, chances, min_books):
        offered.setdefault(chosen, []).append(leg)
    bets = []
    for legs in offered.values():
        # The sort is stable, so the owner's books keep their order at the same price.
        best, *rest = sorted(legs, key=lambda leg: -leg.price)
        bet = SmartBet(best, rest[0] if rest else None)
        if bet.edge >= min_edge:
            bets.append(bet)
    return sorted(bets, key=_order)


def size_stakes(
    bets: Sequence[SmartBet],
    limits: StakeLimits,
    fraction: float = DEFAULT_KELLY_FRACTION,
) -> list[SmartBet]:
    """The bets, each with a stake of `fraction` of its Kelly amount, inside the limits.

    The bets are taken in the order given, which is largest edge first from `find_bets`.
    No bet is staked more than the maximum stake. Bets on one game tend to win or lose
    together, so between them they share one maximum stake, and the owner's open bets on
    the game count toward it. The stakes of the whole list
    never add up to more than the budget, or than the room before a loss limit: if every
    bet on the list lost, the limit would still hold. A bet that a limit leaves nothing
    for keeps its place with a stake of zero.
    """
    budget_left = limits.budget
    loss_left = math.inf if limits.loss_room is None else limits.loss_room
    left_by_game: dict[str, float] = {}
    sized = []
    for bet in bets:
        game = bet.leg.event.event_id
        game_left = left_by_game.get(game, max(limits.max_stake - limits.on_game(game), 0.0))
        wanted = kelly_stake(limits.budget, bet.leg.price, bet.leg.probability, fraction=fraction)
        amount, held_by = wanted, None
        ceilings: tuple[tuple[float, Limit], ...] = (
            (limits.max_stake, "max_stake"),
            (game_left, "game"),
            (budget_left, "budget"),
            (loss_left, "loss_limit"),
        )
        for ceiling, limit in ceilings:
            if amount > ceiling:
                amount, held_by = ceiling, limit
        amount = _whole_cents(amount)
        budget_left -= amount
        loss_left -= amount
        left_by_game[game] = game_left - amount
        sized.append(replace(bet, stake=Stake(amount, wanted, held_by)))
    return sized


def _owner_legs(
    games: Sequence[Event], chances: Mapping[Selection, FairChance], min_books: int
) -> Iterator[tuple[Selection, Leg]]:
    """Every outcome the owner's books price whose line enough books price in full."""
    for event in games:
        for key in OWNER_BOOKS:
            book = event.book(key)
            for market in book.markets if book else ():
                for outcome in market.outcomes:
                    chosen = selection(event, market, outcome)
                    chance = chances.get(chosen)
                    if chance is not None and chance.books >= min_books:
                        yield chosen, Leg(event, key, market.key, outcome, market.updated, chance)


def _order(bet: SmartBet) -> tuple[float, datetime, str, str, str, float]:
    """Largest edge first, and then a fixed order so the same prices give the same list."""
    leg = bet.leg
    outcome = leg.outcome
    return (
        -bet.edge,
        leg.event.kickoff,
        leg.event.event_id,
        leg.market,
        outcome.name,
        outcome.point or 0.0,
    )


def _whole_cents(amount: float) -> float:
    """An amount rounded down to the cent, so a stake never passes a limit by rounding."""
    # The nudge keeps an amount such as 0.29, which is stored a hair under, at 29 cents.
    return max(math.floor(amount * 100.0 + 1e-6), 0) / 100.0
