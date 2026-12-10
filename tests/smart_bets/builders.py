"""Synthetic prices for the smart bets tests. Every game and price here is made up."""

from sports_tools.odds.consensus import FairChance
from sports_tools.odds.models import BookOdds, Event, Outcome
from sports_tools.promos.optimizer import Leg
from sports_tools.smart_bets.finder import SmartBet
from tests.promos.builders import UPDATED, book, event, moneyline, price

# Four books that are read only for their prices, all on the same even line.
OTHER_BOOKS = ("betmgm", "betrivers", "pinnacle", "lowvig")


def market_books(home: float = -110, away: float = -110) -> list[BookOdds]:
    """The four other books, each with the same moneyline in American odds."""
    return [book(key, moneyline(home, away)) for key in OTHER_BOOKS]


def game_with(*owner_books: BookOdds, event_id: str = "game-1") -> Event:
    """A game the four other books price evenly, with the owner's books as given."""
    return event(*market_books(), *owner_books, event_id=event_id)


def bet(
    american: float, probability: float, event_id: str = "game-1", name: str = "Home Team"
) -> SmartBet:
    """A bet with a fair chance chosen by hand, to test the stakes without a consensus."""
    leg = Leg(
        event(event_id=event_id),
        "fanduel",
        "h2h",
        Outcome(name, price(american)),
        UPDATED,
        FairChance(probability, 6),
    )
    return SmartBet(leg)
