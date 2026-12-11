"""A fair chance for each outcome, as the consensus of the books that price it.

Each book's margin is removed from its own prices first, which needs every side of a line
at that book. The fair chances are then averaged across the books that show exactly the
same line. The result is an estimate of what the market believes, and no better than the
prices it is worked out from.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass

from sports_tools.odds.maths import MIN_OUTCOMES, MarginMethod, fair_probabilities
from sports_tools.odds.models import OWNER_BOOKS, BookOdds, Event, Market, Outcome

# A fair chance from fewer books than this is thin: a consensus of the owner's own books
# and one or two others says little about the market. The smart bets leave such a line
# out, and the promotions report warns about it.
TRUSTED_BOOKS = 4

# The books a fair chance is averaged over: the owner's two, and eight more that are read
# only for their prices. The keys are The Odds API's, from its bookmaker list. Ten is the
# most that costs the same as one region, and Pinnacle joins without paying for a second.
CONSENSUS_BOOKS = (
    *OWNER_BOOKS,
    "betmgm",
    "betonlineag",
    "betrivers",
    "circasports",
    "fanatics",
    "lowvig",
    "pinnacle",
    "williamhill_us",
)

# The two sides of a total or a player prop. Both carry the same threshold, whereas the
# two sides of a spread carry opposite handicaps.
_TOTAL_SIDES = frozenset({"Over", "Under"})


@dataclass(frozen=True)
class Selection:
    """One outcome of one market on one game, named the same way at every book."""

    event_id: str
    market: str
    name: str
    point: float | None = None
    description: str | None = None


@dataclass(frozen=True)
class FairChance:
    """An outcome's chance with the margin removed, and how many books it is averaged over."""

    probability: float
    books: int
    # How many of those books show the line with one side only, so that what they add is
    # an estimate: see `one_sided_chance`.
    estimated: int = 0


@dataclass(frozen=True)
class BookChance:
    """One book's fair chance for an outcome, and whether it had to be estimated."""

    probability: float
    estimated: bool = False


# A book's alternate lines are in a market of their own, named after the market they are
# alternatives to: "player_points_alternate" beside "player_points".
ALTERNATE = "_alternate"

# How far an estimate for a line with one side was from the answer, in percentage points,
# on average. Measured on 2026-12-11 with `one_sided_chance` on one game's player points:
# 21 lines that one book showed with the over alone and another book priced on both
# sides. One book's estimate missed the other books' fair chance by 2.8 points on average
# and ran 1.0 high. The estimates of the books averaged, as a consensus takes them, missed
# by 2.6 and ran 0.7 high, on 12 lines. Taking nothing out of the price missed by 4.3,
# all of it high. Books that price both sides of a line differ from their own consensus by
# 0.9, so the estimate is some three times rougher than a full line. One game is a small
# sample, and all but one of those lines were a point from the book's main line: an
# estimate further from it is less sure than this figure says. Measure it again on more
# games before leaning on it.
TYPICAL_ESTIMATE_MISS = 2.8


def selection(event: Event, market: Market, outcome: Outcome) -> Selection:
    return Selection(event.event_id, market.key, outcome.name, outcome.point, outcome.description)


def line(market: Market, outcome: Outcome) -> tuple[Outcome, ...] | None:
    """Every side of the line `outcome` belongs to, itself included, in the book's order.

    Between them the sides cover every result, so their implied chances hold the book's
    whole margin. None means the book does not show the line in full, and no fair price
    can be worked out from it.
    """
    same = [other for other in market.outcomes if other.description == outcome.description]
    if outcome.point is None:
        sides = [other for other in same if other.point is None]
    else:
        partner_point = outcome.point if outcome.name in _TOTAL_SIDES else -outcome.point
        sides = [
            other
            for other in same
            if other == outcome or (other.name != outcome.name and other.point == partner_point)
        ]
    names = {side.name for side in sides}
    if len(sides) < MIN_OUTCOMES or len(names) != len(sides):
        return None
    return tuple(sides)


def opposite(market: Market, outcome: Outcome) -> Outcome | None:
    """The other side of a two-sided line, which is the bet that hedges `outcome`."""
    sides = line(market, outcome)
    if sides is None or len(sides) != MIN_OUTCOMES:
        return None
    return next(side for side in sides if side != outcome)


def family(market_key: str) -> str:
    """The market an alternate market's lines are alternatives to, or the market itself."""
    return market_key.removesuffix(ALTERNATE)


def one_sided_chance(
    book: BookOdds, market: Market, outcome: Outcome, method: MarginMethod = "power"
) -> float | None:
    """An estimate of the fair chance of an outcome whose line a book shows one side of.

    Books show a player's main line with an over and an under, and his other lines, such
    as "25 points or more", with the over alone. A margin cannot be taken out of one
    price. It can be taken out of the same side of the nearest line the book does show in
    full, for the same player, in the same market or its alternate. The same share of
    the margin is then taken out of this price: with the power method the same exponent,
    and otherwise the same proportion.

    None when the book shows no such line in full, or the outcome has no line at all.
    """
    if outcome.point is None:
        return None
    nearest: tuple[float, float, float] | None = None
    for other in book.markets:
        if family(other.key) != family(market.key):
            continue
        for side in other.outcomes:
            if (side.name, side.description) != (outcome.name, outcome.description):
                continue
            sides = line(other, side)
            if side.point is None or sides is None:
                continue
            fair = fair_probabilities([each.price for each in sides], method)[sides.index(side)]
            found = (abs(side.point - outcome.point), 1.0 / side.price, fair)
            nearest = found if nearest is None else min(nearest, found)
    if nearest is None:
        return None
    _, implied, fair = nearest
    quoted = 1.0 / outcome.price
    if method == "power":
        # The power method raises every implied chance to one exponent. This is his.
        return float(quoted ** (math.log(fair) / math.log(implied)))
    return quoted * fair / implied


def book_chance(
    book: BookOdds, market: Market, outcome: Outcome, method: MarginMethod = "power"
) -> BookChance | None:
    """One book's fair chance for an outcome: from the full line, or else an estimate.

    None when the book shows neither both sides of the line nor a full line to take its
    margin from.
    """
    sides = line(market, outcome)
    if sides is not None:
        fair = fair_probabilities([side.price for side in sides], method)
        return BookChance(fair[sides.index(outcome)])
    estimate = one_sided_chance(book, market, outcome, method)
    return None if estimate is None else BookChance(estimate, estimated=True)


def fair_chances(
    events: Iterable[Event], method: MarginMethod = "power"
) -> dict[Selection, FairChance]:
    """The consensus fair chance of every outcome that some book prices in full.

    `power` is the default because it takes more of the margin from the longer prices,
    where bookmakers tend to put it. The other method would rate long shots too highly.
    """
    chances: dict[Selection, list[float]] = {}
    for event in events:
        for book in event.books:
            for market in book.markets:
                for outcome in market.outcomes:
                    sides = line(market, outcome)
                    if sides is None:
                        continue
                    fair = fair_probabilities([side.price for side in sides], method)
                    chances.setdefault(selection(event, market, outcome), []).append(
                        fair[sides.index(outcome)]
                    )
    return {
        key: FairChance(sum(values) / len(values), len(values)) for key, values in chances.items()
    }
