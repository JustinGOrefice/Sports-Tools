"""Promotions, as the owner enters them in a file.

A sportsbook shows its promotions only to a logged-in customer, and this tool never logs
in to one, so each promotion is typed in by hand: its kind, its limits, its expiry and its
terms. The file is TOML, with one `[[promotion]]` table for each. `promos.example.toml`
shows every kind.

The file describes the owner's own accounts, so it stays out of the repository:
`promos.toml` is ignored by git.
"""

import tomllib
from collections.abc import Iterable
from datetime import date, datetime, time
from pathlib import Path
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from sports_tools.odds.maths import decimal_from_american
from sports_tools.odds.models import DRAFTKINGS, FANDUEL, FEATURED_MARKETS, Event
from sports_tools.odds.the_odds_api import NFL

# The owner bets in Pennsylvania, so a date or a time without a zone is Eastern time.
PENNSYLVANIA = ZoneInfo("America/New_York")
END_OF_DAY = time(23, 59, 59)

# The share of a bonus bet's face value counted as cash when a promotion pays out in
# bonus bets, as a percentage. It is a rule of thumb for a bonus bet played at long odds;
# a promotion can set its own with `bonus_bet_value`.
DEFAULT_BONUS_BET_VALUE = 70.0

MIN_LEGS = 2

Dollars = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Percent = Annotated[float, Field(gt=0, allow_inf_nan=False)]
# A percentage that cannot pass 100, such as the share of a stake that is refunded.
Share = Annotated[float, Field(gt=0, le=100)]
AmericanOdds = Annotated[float, Field(allow_inf_nan=False)]


class PromoFileError(Exception):
    """The promotions file is missing, or something in it cannot be used."""


class Promotion(BaseModel):
    """What every promotion carries: where it is, when it ends and what limits it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(min_length=1)]
    # Bets are only ever recommended at the books the owner has accounts at.
    book: Literal["fanduel", "draftkings"]
    # The last moment the promotion can be used. Without one it never lapses.
    expires: AwareDatetime | None = None
    # The promotion's own terms, in the owner's words. They are shown with every
    # recommendation, because the tool checks only the limits below.
    terms: str = ""
    # The Odds API's name for the sport, or several of them for a promotion that covers
    # more than one, such as any fight in boxing or mixed martial arts.
    sport: str | tuple[str, ...] = NFL
    markets: tuple[str, ...] = tuple(sorted(FEATURED_MARKETS))
    # American odds, as the books show them: -200 means "-200 or longer".
    min_odds: AmericanOdds | None = None
    max_odds: AmericanOdds | None = None
    # Parts of team names. With any given, only games with a matching team count.
    games: tuple[str, ...] = ()
    # The first and the last moment a game may kick off, for a promotion that is only for
    # the games of certain days. `expires` is when the bet has to be placed by, which says
    # nothing about when its game is played.
    kickoff_from: AwareDatetime | None = None
    kickoff_to: AwareDatetime | None = None

    @field_validator("expires", "kickoff_to", mode="before")
    @classmethod
    def _in_eastern_time(cls, value: object) -> object:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=PENNSYLVANIA)
        if isinstance(value, date):
            return datetime.combine(value, END_OF_DAY, PENNSYLVANIA)
        return value

    @field_validator("kickoff_from", mode="before")
    @classmethod
    def _from_the_start_of_the_day(cls, value: object) -> object:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=PENNSYLVANIA)
        if isinstance(value, date):
            return datetime.combine(value, time.min, PENNSYLVANIA)
        return value

    @field_validator("sport")
    @classmethod
    def _named_sports(cls, value: str | tuple[str, ...]) -> str | tuple[str, ...]:
        names = (value,) if isinstance(value, str) else value
        if not names or any(not name.strip() for name in names):
            raise ValueError("a sport needs a name, as The Odds API spells it")
        if len(set(names)) != len(names):
            raise ValueError("a sport is named twice")
        return value

    @field_validator("markets")
    @classmethod
    def _featured_markets(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        other = sorted(set(value) - FEATURED_MARKETS)
        if other or not value:
            allowed = ", ".join(sorted(FEATURED_MARKETS))
            raise ValueError(f"only these markets are priced so far: {allowed}")
        return tuple(sorted(set(value)))

    @field_validator("min_odds", "max_odds")
    @classmethod
    def _american(cls, value: float) -> float:
        decimal_from_american(value)
        return value

    @model_validator(mode="after")
    def _odds_in_order(self) -> Self:
        low, high = self.min_price, self.max_price
        if low is not None and high is not None and low > high:
            raise ValueError("min_odds is longer than max_odds")
        return self

    @model_validator(mode="after")
    def _kickoffs_in_order(self) -> Self:
        first, last = self.kickoff_from, self.kickoff_to
        if first is not None and last is not None and first > last:
            raise ValueError("kickoff_from is after kickoff_to")
        return self

    @property
    def sports(self) -> tuple[str, ...]:
        """Every sport the promotion covers. Most cover one."""
        return (self.sport,) if isinstance(self.sport, str) else self.sport

    def covers(self, kickoff: datetime) -> bool:
        """Whether a game that kicks off then is one of the promotion's games."""
        first, last = self.kickoff_from, self.kickoff_to
        return (first is None or kickoff >= first) and (last is None or kickoff <= last)

    def names(self, event: Event) -> bool:
        """Whether a game is one the promotion is for: by its teams and by its kickoff."""
        if not self.covers(event.kickoff):
            return False
        if not self.games:
            return True
        teams = f"{event.away_team or ''} {event.home_team or ''}".casefold()
        return any(game.casefold() in teams for game in self.games)

    @property
    def min_price(self) -> float | None:
        """The shortest decimal price the promotion accepts."""
        return None if self.min_odds is None else decimal_from_american(self.min_odds)

    @property
    def max_price(self) -> float | None:
        """The longest decimal price the promotion accepts."""
        return None if self.max_odds is None else decimal_from_american(self.max_odds)

    @property
    def other_book(self) -> str:
        """The owner's other book, which is where a hedge goes."""
        return DRAFTKINGS if self.book == FANDUEL else FANDUEL

    def active(self, now: datetime) -> bool:
        return self.expires is None or now <= self.expires

    def accepts(self, price: float) -> bool:
        """Whether a price is inside the promotion's odds limits."""
        low, high = self.min_price, self.max_price
        return (low is None or price >= low) and (high is None or price <= high)


class _PaysInBonusBets(Promotion):
    # What a dollar of bonus bets is counted as in cash, as a percentage.
    bonus_bet_value: Share = DEFAULT_BONUS_BET_VALUE


class BonusBet(Promotion):
    """A bet whose stake is not returned: a win pays only the profit."""

    kind: Literal["bonus_bet"]
    amount: Dollars


class ProfitBoost(Promotion):
    """A boost to the winnings of one bet."""

    kind: Literal["profit_boost"]
    # 30 is a 30% profit boost.
    boost: Percent
    max_stake: Dollars
    # The most the boost can add to the winnings, where the promotion caps it.
    max_extra: Dollars | None = None


class NoSweat(_PaysInBonusBets):
    """A bet that is refunded if it loses. Also called a second-chance bet."""

    kind: Literal["no_sweat"]
    max_stake: Dollars
    # The share of a losing stake that comes back, as a percentage.
    refund: Share = 100.0
    refund_as: Literal["bonus_bet", "cash"] = "bonus_bet"

    @property
    def refund_value(self) -> float:
        """What the refund is worth in cash for each dollar staked."""
        share = self.refund / 100.0
        return share if self.refund_as == "cash" else share * self.bonus_bet_value / 100.0


class DepositMatch(Promotion):
    """A bonus for a deposit, released once enough has been wagered."""

    kind: Literal["deposit_match"]
    # The bonus in dollars.
    amount: Dollars
    # How much must be wagered: either in dollars, or as a multiple of the bonus.
    wagering: Dollars | None = None
    playthrough: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def _one_requirement(self) -> Self:
        if (self.wagering is None) == (self.playthrough is None):
            raise ValueError("give either wagering or playthrough")
        return self

    @property
    def required_wagering(self) -> float:
        if self.wagering is not None:
            return self.wagering
        return self.amount * (self.playthrough or 0.0)


class BetAndGet(_PaysInBonusBets):
    """A qualifying bet that earns bonus bets."""

    kind: Literal["bet_and_get"]
    # The qualifying stake in dollars.
    stake: Dollars
    # The bonus bets it earns, in dollars.
    bonus: Dollars
    # Whether the bonus is paid only if the qualifying bet wins.
    requires_win: bool = False

    @property
    def bonus_value(self) -> float:
        """What the bonus bets are worth in cash."""
        return self.bonus * self.bonus_bet_value / 100.0


class _Parlay(Promotion):
    # How many legs the parlay needs.
    legs: Annotated[int, Field(ge=MIN_LEGS)]
    # The shortest odds a leg may have, in American odds.
    min_leg_odds: AmericanOdds | None = None
    max_stake: Dollars

    @field_validator("min_leg_odds")
    @classmethod
    def _american_leg(cls, value: float) -> float:
        decimal_from_american(value)
        return value

    @property
    def min_leg_price(self) -> float | None:
        return None if self.min_leg_odds is None else decimal_from_american(self.min_leg_odds)


class ParlayBoost(_Parlay):
    """A boost to the winnings of a parlay."""

    kind: Literal["parlay_boost"]
    boost: Percent
    max_extra: Dollars | None = None


class ParlayInsurance(_Parlay, _PaysInBonusBets):
    """A parlay that is refunded when exactly one leg loses."""

    kind: Literal["parlay_insurance"]
    refund: Share = 100.0

    @property
    def refund_value(self) -> float:
        """What the refund is worth in cash for each dollar staked."""
        return self.refund / 100.0 * self.bonus_bet_value / 100.0


class BoostedPrice(Promotion):
    """One named bet at a price the book has raised, such as a player to reach a number.

    Every other kind is given a rule and finds its own best bet. This one is told its bet:
    the game, the market, the side, the line and, for a prop, the player. The price is
    the promotion's, so what is read is what the books pay for the same bet without it.
    """

    kind: Literal["boosted_price"]
    # The boosted price, in American odds.
    odds: AmericanOdds
    max_stake: Dollars
    # The market the bet is in, by The Odds API's key, such as "player_points". Two can be
    # named when books show the line in either, such as a player's points and their
    # alternate lines. Each one costs a credit for the game.
    market: str | tuple[str, ...]
    # The side: a team, or "Over", "Under", "Yes" or "No".
    pick: Annotated[str, Field(min_length=1)]
    # The line: 29.5 for "30 or more".
    point: Annotated[float, Field(allow_inf_nan=False)] | None = None
    # The player a prop is about, or part of his name.
    player: str | None = None

    @field_validator("odds")
    @classmethod
    def _american_price(cls, value: float) -> float:
        decimal_from_american(value)
        return value

    @field_validator("market")
    @classmethod
    def _named_markets(cls, value: str | tuple[str, ...]) -> str | tuple[str, ...]:
        names = (value,) if isinstance(value, str) else value
        if not names or any(not name.strip() for name in names):
            raise ValueError("a market needs a name, as The Odds API spells it")
        if len(set(names)) != len(names):
            raise ValueError("a market is named twice")
        return value

    @model_validator(mode="after")
    def _names_its_game(self) -> Self:
        # Every game read costs a credit for each market, so the bet's game is asked for.
        if not self.games:
            raise ValueError('a boosted price needs its game: games = ["part of a team\'s name"]')
        if len(self.sports) > 1:
            raise ValueError("a boosted price is on one game, so it names one sport")
        # A team's name fits its next game as well as this one. Without a day, the bet
        # would pass to that game once this one is over and off the list.
        if self.kickoff_to is None and self.expires is None:
            raise ValueError(
                "a boosted price needs the day of its game or its expiry: "
                "kickoff_to = 2026-12-13, or expires"
            )
        return self

    def its_game(self, events: Iterable[Event]) -> Event | None:
        """The one game the bet is on, among a sport's games. None when there is none.

        A team's name fits every game it has to play. The bet is on one of them: the first
        to kick off, which is how `bets add --game` takes a team's name too, and a kickoff
        window chooses a later one. A game in play is still listed and still the bet's
        game, so the caller asks whether it has started: the bet does not pass to the
        team's next game when this one kicks off.
        """
        games = [event for event in events if self.names(event)]
        return min(games, key=lambda event: event.kickoff, default=None)

    @property
    def price(self) -> float:
        """The boosted price, as a decimal price."""
        return decimal_from_american(self.odds)

    @property
    def market_keys(self) -> tuple[str, ...]:
        """Every market the bet is looked for in."""
        return (self.market,) if isinstance(self.market, str) else self.market


type AnyPromotion = (
    BonusBet
    | ProfitBoost
    | NoSweat
    | DepositMatch
    | BetAndGet
    | ParlayBoost
    | ParlayInsurance
    | BoostedPrice
)


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    promotion: tuple[Annotated[AnyPromotion, Field(discriminator="kind")], ...] = ()


def parse_promotions(text: str) -> list[AnyPromotion]:
    """The promotions in the text of a promotions file."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise PromoFileError(f"the promotions file is not valid TOML: {error}") from None
    try:
        return list(_File.model_validate(data).promotion)
    except ValidationError as error:
        raise PromoFileError(_problems(data, error)) from None


def load_promotions(path: Path) -> list[AnyPromotion]:
    """The promotions in a file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PromoFileError(
            f"there is no promotions file at {path}. Copy promos.example.toml to promos.toml "
            "and enter your own, or pass --file."
        ) from None
    except (OSError, UnicodeDecodeError) as error:
        raise PromoFileError(
            f"the promotions file at {path} could not be read ({type(error).__name__})"
        ) from None
    return parse_promotions(text)


def _problems(data: object, error: ValidationError) -> str:
    """Each problem with the file, naming the promotion and the setting at fault."""
    entries = data.get("promotion") if isinstance(data, dict) else None
    lines = []
    for issue in error.errors():
        location = [part for part in issue["loc"] if not _is_kind_tag(part)]
        where = "the promotions file"
        if len(location) > 1 and location[0] == "promotion" and isinstance(location[1], int):
            index = location[1]
            entry = entries[index] if isinstance(entries, list) and index < len(entries) else None
            name = entry.get("name") if isinstance(entry, dict) else None
            where = f"promotion {index + 1}" + (f" ({name})" if isinstance(name, str) else "")
            location = location[2:]
        setting = ".".join(str(part) for part in location)
        message = issue["msg"].removeprefix("Value error, ")
        lines.append(f"{where}: {setting + ': ' if setting else ''}{message}")
    return "the promotions file has problems:\n  " + "\n  ".join(lines)


_KINDS = frozenset(
    {
        "bonus_bet",
        "profit_boost",
        "no_sweat",
        "deposit_match",
        "bet_and_get",
        "parlay_boost",
        "parlay_insurance",
    }
)


def _is_kind_tag(part: object) -> bool:
    """Whether a part of an error's location is the kind pydantic matched, not a setting."""
    return isinstance(part, str) and part in _KINDS
