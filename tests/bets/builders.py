"""Made-up bets for the bet log tests. No bet here was ever placed."""

from datetime import datetime
from typing import Any

from sports_tools.bets.models import Bet
from sports_tools.promos.models import PENNSYLVANIA
from tests.odds.fakes import EVENT_ID

# A Sunday, half an hour before the fake game kicks off.
KICKOFF = datetime(2026, 12, 13, 13, 0, tzinfo=PENNSYLVANIA)
NOW = datetime(2026, 12, 13, 12, 30, tzinfo=PENNSYLVANIA)
PLACED = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
GAME = "Dallas Cowboys at Kansas City Chiefs"


def bet(**overrides: Any) -> Bet:
    """An open bet on the favourite to cover, unless the overrides say otherwise."""
    values: dict[str, Any] = {
        "id": 1,
        "placed": PLACED,
        "book": "fanduel",
        "event": GAME,
        "kickoff": KICKOFF,
        "market": "spreads",
        "selection": "Kansas City Chiefs",
        "point": -6.5,
        "odds": -110,
        "stake": 20,
        "event_id": EVENT_ID,
    }
    return Bet.model_validate(values | overrides)


def settled(result: str, **overrides: Any) -> Bet:
    """A bet that ended at the final whistle, three hours after kickoff."""
    values = {"result": result, "settled": KICKOFF.replace(hour=16)} | overrides
    return bet(**values)
