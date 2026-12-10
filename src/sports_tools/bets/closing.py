"""Closing prices, and what a bet was worth against them.

The closing price is the last price a book shows before kickoff. Beating it, bet after
bet, is the best early sign that picks are good, long before a win-loss record means
anything. The Odds API sells past prices on paid plans only, so the closing price is read
shortly before kickoff and kept in the log.

Only moneylines, spreads and totals are captured. One call covers every game of a sport
and costs one credit for each of those markets that an open bet is on.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sports_tools.bets.models import Bet
from sports_tools.odds.consensus import FairChance, Selection, fair_chances
from sports_tools.odds.maths import american_from_decimal, decimal_from_american, edge
from sports_tools.odds.models import FEATURED_MARKETS, SPREADS, TOTALS, Event

# How long before kickoff a price is still read as the closing price.
CLOSING_WINDOW = timedelta(minutes=60)

# Prices this close count as the same price: American odds are whole numbers.
_SAME_PRICE = 1e-9

AHEAD = "ahead"
LEVEL = "level"
BEHIND = "behind"


@dataclass(frozen=True)
class Missed:
    """A bet whose closing price could not be read, and why."""

    bet: Bet
    reason: str


@dataclass(frozen=True)
class Capture:
    """The log after a capture, with the bets that got a closing price and the rest."""

    bets: list[Bet]
    captured: list[Bet]
    missed: list[Missed]


@dataclass(frozen=True)
class ClosingValue:
    """How a bet compares with the closing price at its own book."""

    # How many points better than the closing line the bet's line is. Zero when the line
    # did not move, and for a moneyline, which has no line.
    line_gain: float
    # How much more the bet pays than the closing price would, as a share: 0.03 is 3%
    # more. None when the line moved, because prices on two lines do not compare.
    price_gain: float | None
    # The bet's edge at the consensus fair chance of the closing line: the expected
    # profit for each dollar staked, had it been placed at the close. None when the line
    # moved, or when no fair chance was read.
    fair_edge: float | None

    @property
    def verdict(self) -> str:
        """Whether the bet beat the close. A moved line decides it before the price."""
        gain = self.line_gain or self.price_gain or 0.0
        if abs(gain) < _SAME_PRICE:
            return LEVEL
        return AHEAD if gain > 0 else BEHIND


def capturable(bet: Bet) -> bool:
    """Whether a closing price can be read for the bet at all.

    A spread or a total needs its line, because the close is compared with it.
    """
    return (
        bet.is_open
        and bet.event_id is not None
        and bet.kickoff is not None
        and bet.market in FEATURED_MARKETS
        and not _line_missing(bet)
    )


def _line_missing(bet: Bet) -> bool:
    return bet.market in (SPREADS, TOTALS) and bet.point is None


def due(bets: Iterable[Bet], now: datetime, window: timedelta = CLOSING_WINDOW) -> list[Bet]:
    """The open bets whose games kick off within the window, and have not started."""
    return [
        bet
        for bet in bets
        if capturable(bet) and bet.kickoff is not None and now < bet.kickoff <= now + window
    ]


def next_due(bets: Iterable[Bet], now: datetime) -> Bet | None:
    """The open bet whose game kicks off next, among those a price can be read for."""
    waiting = [bet for bet in bets if capturable(bet) and bet.kickoff and bet.kickoff > now]
    return min(waiting, key=lambda bet: bet.kickoff or now, default=None)


def capture(
    bets: Sequence[Bet], wanted: Sequence[Bet], events: Iterable[Event], now: datetime
) -> Capture:
    """Read the closing price of each wanted bet from the events, and put it in the log.

    A later capture replaces an earlier one, so the last one before kickoff stands.
    """
    games = {event.event_id: event for event in events}
    chances = fair_chances(games.values())
    captured: list[Bet] = []
    missed: list[Missed] = []
    for bet in wanted:
        event = games.get(bet.event_id or "")
        result = _closing(bet, event, chances, now)
        if isinstance(result, str):
            missed.append(Missed(bet, result))
        else:
            captured.append(result)
    changed = {bet.id: bet for bet in captured}
    return Capture([changed.get(bet.id, bet) for bet in bets], captured, missed)


def _closing(
    bet: Bet, event: Event | None, chances: Mapping[Selection, FairChance], now: datetime
) -> Bet | str:
    """The bet with its closing price filled in, or the reason there is none."""
    if event is None:
        return "the odds provider no longer lists this game"
    if event.started(now) or event.started(event.fetched_at):
        return "the game has kicked off"
    book = event.book(bet.book)
    market = book.market(bet.market) if book else None
    if market is None:
        return "your book shows no price for this market now"
    outcome = next(
        (
            outcome
            for outcome in market.outcomes
            if outcome.name.casefold() == bet.selection.casefold() and not outcome.description
        ),
        None,
    )
    if outcome is None:
        return f"your book's market has no side called {bet.selection}"
    fair = chances.get(Selection(event.event_id, market.key, outcome.name, outcome.point))
    return bet.model_copy(
        update={
            "closing_odds": float(american_from_decimal(outcome.price)),
            "closing_point": outcome.point,
            "closing_fair": fair.probability if fair else None,
            "closing_seen": event.fetched_at,
        }
    )


def line_gain(bet: Bet) -> float:
    """How many points better than the closing line the bet's line is.

    A spread is better with a larger handicap: +7.5 beats +6.5, and -6.5 beats -7.5. An
    over is better with a lower total, and an under with a higher one.
    """
    if bet.point is None or bet.closing_point is None:
        return 0.0
    if bet.market == SPREADS:
        return bet.point - bet.closing_point
    if bet.market == TOTALS:
        moved = bet.point - bet.closing_point
        return -moved if bet.selection.casefold() == "over" else moved
    return 0.0


def closing_value(bet: Bet) -> ClosingValue | None:
    """How the bet compares with its closing price.

    None when none was captured, and for a spread or a total logged without its line:
    the closing price may be for another line, so there is nothing to compare.
    """
    if bet.closing_odds is None or _line_missing(bet):
        return None
    gain = line_gain(bet)
    if gain:
        return ClosingValue(gain, None, None)
    price_gain = bet.price / decimal_from_american(bet.closing_odds) - 1.0
    fair_edge = None if bet.closing_fair is None else edge(bet.price, bet.closing_fair)
    return ClosingValue(0.0, price_gain, fair_edge)


def lead_time(bet: Bet) -> timedelta | None:
    """How long before kickoff the closing price was seen."""
    if bet.closing_seen is None or bet.kickoff is None:
        return None
    return bet.kickoff - bet.closing_seen
