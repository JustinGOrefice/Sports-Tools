"""Odds as the rest of the tool sees them, whichever provider they came from.

Prices are decimal odds. Books and markets are named by short keys, such as `fanduel` and
`spreads`, and each provider's adapter maps its own names onto them.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

# The books the owner has accounts at. Bets are only ever recommended at these; any other
# book is read for its prices alone.
FANDUEL = "fanduel"
DRAFTKINGS = "draftkings"
OWNER_BOOKS = (FANDUEL, DRAFTKINGS)

# The markets a provider returns for every game of a sport in one call.
MONEYLINE = "h2h"
SPREADS = "spreads"
TOTALS = "totals"
FEATURED_MARKETS = frozenset({MONEYLINE, SPREADS, TOTALS})


class OddsError(Exception):
    """The odds provider could not be reached, or answered with something unusable."""


class OddsKeyError(OddsError):
    """The provider's API key is missing, or the provider did not accept it."""


class OddsQuotaError(OddsError):
    """The provider's quota is used up."""


class OddsNotFoundError(OddsError):
    """The provider has no such sport or event."""


class OddsNotKeptError(OddsError):
    """No answer kept from the provider holds these prices, and none is to be fetched."""


@dataclass(frozen=True)
class Outcome:
    """One side of a market, and its price."""

    # A team, "Over" or "Under", or "Yes" or "No".
    name: str
    price: float
    # The line: the handicap for a spread, or the threshold for a total or a player prop.
    point: float | None = None
    # The player a prop is about.
    description: str | None = None


@dataclass(frozen=True)
class Market:
    """One book's prices for one kind of bet on an event."""

    key: str
    # When the provider last saw these prices at the book.
    updated: datetime
    outcomes: tuple[Outcome, ...]

    def age(self, now: datetime) -> timedelta:
        """How old the prices are. Show it wherever a price is shown."""
        return max(now - self.updated, timedelta(0))


@dataclass(frozen=True)
class BookOdds:
    """One book's markets for an event."""

    book: str
    title: str
    markets: tuple[Market, ...]

    def market(self, key: str) -> Market | None:
        return next((market for market in self.markets if market.key == key), None)


@dataclass(frozen=True)
class Event:
    """A game, with the prices each book offers on it."""

    event_id: str
    sport: str
    kickoff: datetime
    home_team: str | None
    away_team: str | None
    # When this was read from the provider. A cached answer keeps its first time.
    fetched_at: datetime
    books: tuple[BookOdds, ...] = ()

    def book(self, key: str) -> BookOdds | None:
        return next((book for book in self.books if book.book == key), None)

    def started(self, now: datetime) -> bool:
        """Whether the game has kicked off, after which its prices are in-play prices."""
        return self.kickoff <= now


@dataclass(frozen=True)
class Usage:
    """How much of a provider's quota is left, as it last reported."""

    remaining: int | None
    used: int | None
    # What the last call cost.
    last_cost: int | None
    as_of: datetime


class OddsSource(Protocol):
    """A provider of odds. The Odds API is the first; the rest of the tool sees only this."""

    def events(self, sport: str) -> list[Event]:
        """The sport's upcoming and in-play games, without prices."""

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        """Every game of the sport, with the featured `markets` at each of the `books`."""

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        """One game with any `markets`, player props included, at each of the `books`."""

    def usage(self) -> Usage | None:
        """The quota left, if the provider has reported one."""
