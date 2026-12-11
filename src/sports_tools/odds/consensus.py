"""A fair chance for each outcome, as the consensus of the books that price it.

Each book's margin is removed from its own prices first, which needs every side of a line
at that book. The fair chances are then averaged across the books that show exactly the
same line. The result is an estimate of what the market believes, and no better than the
prices it is worked out from.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from sports_tools.odds.maths import MIN_OUTCOMES, MarginMethod, fair_probabilities
from sports_tools.odds.models import OWNER_BOOKS, Event, Market, Outcome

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
