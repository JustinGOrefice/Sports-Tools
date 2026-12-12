"""A bet, as the log holds it.

The tool never logs in to a sportsbook, so every bet is typed in or imported by the owner.
A bet carries what a record of gambling winnings and losses needs: the date, the kind of
wager, the book it was placed at, and the amount won or lost. ROADMAP.md, "Phase 6", has
the sources for that list.

Odds are American odds here, as the books show them and as the owner types them. The
arithmetic uses the decimal price.
"""

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from sports_tools.odds.maths import decimal_from_american
from sports_tools.odds.models import FEATURED_MARKETS
from sports_tools.odds.the_odds_api import NFL
from sports_tools.promos.models import PENNSYLVANIA

# How a bet ended. A push and a void both return the stake. A cash-out pays whatever the
# book offered, so it needs the amount.
Result = Literal["open", "won", "lost", "push", "void", "cash_out"]
RESULTS: tuple[Result, ...] = ("open", "won", "lost", "push", "void", "cash_out")

# Dates as a spreadsheet writes them, tried after the ISO forms.
_OTHER_FORMATS = ("%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M", "%m/%d/%Y")


class BetsError(Exception):
    """The bet log or the bankroll rules are missing, or something in them cannot be used."""


def parse_moment(value: object) -> object:
    """A date or a time as typed, in Eastern time unless it carries a zone of its own.

    The owner bets in Pennsylvania, so `2026-12-13 13:00` is one o'clock Eastern. A date
    alone is the start of that day.
    """
    if isinstance(value, str):
        text = value.strip()
        try:
            value = datetime.fromisoformat(text)
        except ValueError:
            for layout in _OTHER_FORMATS:
                try:
                    value = datetime.strptime(text, layout)  # noqa: DTZ007 - the zone is set below
                    break
                except ValueError:
                    continue
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=PENNSYLVANIA)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=PENNSYLVANIA)
    return value


Moment = Annotated[AwareDatetime, BeforeValidator(parse_moment)]
Dollars = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Text = Annotated[str, Field(min_length=1)]


class Bet(BaseModel):
    """One bet. The closing fields are filled in later, by the closing-price capture."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    # The bet's number in the log, counted from 1.
    id: Annotated[int, Field(ge=1)]
    placed: Moment
    # The tool covers the owner's own accounts, which are at these two books.
    book: Literal["fanduel", "draftkings"]
    sport: Text = NFL
    # The game in words, such as "Dallas Cowboys at Kansas City Chiefs".
    event: Text
    kickoff: Moment | None = None
    # The kind of wager: "h2h" for a moneyline, "spreads", "totals", or any other name,
    # such as "parlay". Only the first three can be given a closing price.
    market: Text
    # The side taken: a team, "Over" or "Under", or whatever describes another kind of bet.
    selection: Text
    # The player a prop is on, by his full name, such as "Patrick Mahomes". A moneyline, a
    # spread or a total is on a team, so it has none.
    player: Text | None = None
    # The line: the handicap for a spread, or the threshold for a total.
    point: Annotated[float, Field(allow_inf_nan=False)] | None = None
    # American odds, as the book showed them when the bet was placed.
    odds: Annotated[float, Field(allow_inf_nan=False)]
    stake: Dollars
    # A bonus bet costs nothing to place, and a win pays the profit without the stake.
    bonus_bet: bool = False
    result: Result = "open"
    # What the book paid back, stake included. It is worked out from the result unless it
    # is given, which a cash-out needs and a dead heat or a late boost can use.
    payout: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    settled: Moment | None = None
    # The odds provider's id for the game, which the closing-price capture looks it up by.
    event_id: str | None = None
    # The book's line and odds for the same side shortly before kickoff, the consensus
    # fair chance of that closing line, and when they were seen.
    closing_odds: Annotated[float, Field(allow_inf_nan=False)] | None = None
    closing_point: Annotated[float, Field(allow_inf_nan=False)] | None = None
    closing_fair: Annotated[float, Field(gt=0, lt=1)] | None = None
    closing_seen: Moment | None = None
    notes: str = ""

    @field_validator("book", "result", mode="before")
    @classmethod
    def _as_a_spreadsheet_writes_it(cls, value: object) -> object:
        """Accept "FanDuel" for fanduel and "Cash out" for cash_out."""
        if isinstance(value, str):
            return "_".join(value.casefold().replace("-", " ").split())
        return value

    @field_validator("odds", "closing_odds")
    @classmethod
    def _american(cls, value: float | None) -> float | None:
        if value is not None:
            decimal_from_american(value)
        return value

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.result == "open" and (self.payout is not None or self.settled is not None):
            raise ValueError("an open bet has no payout and no settled date")
        if self.result == "cash_out" and self.payout is None:
            raise ValueError("a cashed-out bet needs its payout")
        if self.result == "lost" and self.payout:
            raise ValueError("a lost bet pays nothing")
        if (self.closing_odds is None) != (self.closing_seen is None):
            raise ValueError("closing_odds and closing_seen go together")
        if self.player is not None and self.market in FEATURED_MARKETS:
            raise ValueError(
                "a moneyline, a spread or a total is on a team: a player is for a prop"
            )
        return self

    @property
    def price(self) -> float:
        """The decimal price the bet was placed at."""
        return decimal_from_american(self.odds)

    @property
    def is_open(self) -> bool:
        return self.result == "open"

    @property
    def cash_staked(self) -> float:
        """The owner's own money on the bet. A bonus bet puts none at risk."""
        return 0.0 if self.bonus_bet else self.stake

    @property
    def returned(self) -> float | None:
        """What the book paid back in cash, stake included. None while the bet is open."""
        if self.is_open:
            return None
        if self.payout is not None:
            return self.payout
        if self.result == "won":
            return self.stake * self.price - (self.stake if self.bonus_bet else 0.0)
        if self.result == "lost":
            return 0.0
        # A push or a void returns the stake. A bonus bet comes back as a bonus bet.
        return self.cash_staked

    @property
    def profit(self) -> float | None:
        """What the bet won or lost in cash. None while it is open."""
        returned = self.returned
        return None if returned is None else returned - self.cash_staked

    @property
    def counted_on(self) -> datetime:
        """The moment the result counts from: when it settled, or the nearest time known."""
        return self.settled or self.kickoff or self.placed
