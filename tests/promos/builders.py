"""Synthetic games and prices for the promotion tests. Every price here is made up."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sports_tools.odds.maths import decimal_from_american
from sports_tools.odds.models import BookOdds, Event, Market, Outcome
from sports_tools.odds.the_odds_api import NFL
from sports_tools.promos.models import AnyPromotion, parse_promotions

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
KICKOFF = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)
UPDATED = NOW - timedelta(minutes=12)


def price(american: float) -> float:
    return decimal_from_american(american)


def moneyline(home: float, away: float, updated: datetime = UPDATED) -> Market:
    """A moneyline in American odds, for the home team and then the away team."""
    return Market(
        "h2h", updated, (Outcome("Home Team", price(home)), Outcome("Away Team", price(away)))
    )


def spread(home: float, away: float, point: float = -3.5) -> Market:
    return Market(
        "spreads",
        UPDATED,
        (Outcome("Home Team", price(home), point), Outcome("Away Team", price(away), -point)),
    )


def total(over: float, under: float, point: float = 44.5) -> Market:
    return Market(
        "totals",
        UPDATED,
        (Outcome("Over", price(over), point), Outcome("Under", price(under), point)),
    )


def book(key: str, *markets: Market) -> BookOdds:
    return BookOdds(key, key.title(), markets)


def event(*books: BookOdds, event_id: str = "game-1", **overrides: Any) -> Event:
    values: dict[str, Any] = {
        "event_id": event_id,
        "sport": NFL,
        "kickoff": KICKOFF,
        "home_team": "Home Team",
        "away_team": "Away Team",
        "fetched_at": NOW,
        "books": books,
    }
    return Event(**(values | overrides))


def promotion(kind: str, **settings: Any) -> AnyPromotion:
    """One promotion, read the way the promotions file is."""
    values = {"name": "Test promotion", "book": "fanduel", "kind": kind} | settings
    lines = ["[[promotion]]"] + [f"{key} = {_toml(value)}" for key, value in values.items()]
    (parsed,) = parse_promotions("\n".join(lines))
    return parsed


def _toml(value: Any) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_toml(item) for item in value) + "]"
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def points(
    player: str, line: float, over: float, under: float | None = None, key: str = "player_points"
) -> Market:
    """A player's points at one line, in American odds. Without `under` it has one side."""
    sides = [Outcome("Over", price(over), line, player)]
    if under is not None:
        sides.append(Outcome("Under", price(under), line, player))
    return Market(key, UPDATED, tuple(sides))
