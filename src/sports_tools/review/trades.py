"""The owner's trades, graded on what each side got afterwards.

A trade is graded two ways, and both are results:

- What each side got in its lineup. A player's points count for the team that got him
  only in the weeks he was on its roster and in its lineup, as Sleeper recorded them. A
  player who scored on the bench, or after he was traded on or dropped, gave that team
  nothing.
- What the players scored afterwards, wherever they played. That is hindsight about the
  players themselves: it says what the owner would have had if a player had stayed,
  whatever any team did with him.

Neither is the decision as it stood on the day. An injury after the trade counts as much
as a bad choice does. The tool gave no advice on the trade, so it has nothing of its own
to compare. A pick that has not been used is listed and not valued.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.review.draft import Outcome
from sports_tools.sleeper.models import BudgetMove, TradedPick


def _total(points: Iterable[float]) -> float:
    """A sum of scores, rounded to the two decimal places a score is given to."""
    return round(sum(points), 2)


@dataclass(frozen=True)
class Moved:
    """A player who changed teams in a trade, and what he gave the team that got him."""

    player_id: str
    name: str
    position: str | None
    # The roster he left and the one he joined.
    sender: int
    receiver: int
    # What he scored in the weeks graded, wherever he played. None when the statistics do
    # not follow his position.
    since: Outcome | None
    # His points in the receiving team's lineup and on its active roster in the weeks
    # graded, and how many of those weeks he started and was on it. Sleeper's list of a
    # week's roster leaves out the reserve and taxi lists, so a week on IR is not counted.
    started: float = 0.0
    rostered: float = 0.0
    weeks_started: int = 0
    weeks_rostered: int = 0
    # The pick he was drafted with, when what changed hands was a pick of this season's
    # draft and the draft has been held since.
    pick: TradedPick | None = None


@dataclass(frozen=True)
class Released:
    """A player a team let go as part of a trade, to make room on its roster."""

    player_id: str
    name: str
    position: str | None
    roster: int
    # What he scored in the weeks graded. None as for `Moved.since`.
    since: Outcome | None


@dataclass(frozen=True)
class Trade:
    transaction_id: str
    # The week Sleeper lists it under, and when it went through.
    week: int | None
    made: datetime | None
    # Every roster in it.
    rosters: tuple[int, ...]
    # The finished weeks it is graded on: those that kicked off after it went through.
    weeks: tuple[int, ...]
    moved: tuple[Moved, ...] = ()
    released: tuple[Released, ...] = ()
    # Picks that changed hands and have not been used, or were used in a draft this review
    # does not read.
    picks: tuple[TradedPick, ...] = ()
    budget: tuple[BudgetMove, ...] = ()
    # The last week the owner's team was in, when the league then put it out. The weeks
    # after it are not graded.
    out_after: int | None = None

    def got(self, roster: int) -> tuple[Moved, ...]:
        """The players a roster got."""
        return tuple(player for player in self.moved if player.receiver == roster)

    def gave(self, roster: int) -> tuple[Moved, ...]:
        """The players a roster gave up."""
        return tuple(player for player in self.moved if player.sender == roster)

    def let_go(self, roster: int) -> tuple[Released, ...]:
        return tuple(player for player in self.released if player.roster == roster)

    def partners(self, roster: int) -> tuple[int, ...]:
        """The other rosters in it, in Sleeper's order."""
        return tuple(other for other in self.rosters if other != roster)


def _since(players: Iterable[Moved | Released]) -> float:
    return _total(player.since.points for player in players if player.since is not None)


@dataclass(frozen=True)
class Ledger:
    """One roster's side of a trade, added up."""

    # What the players it got scored in its lineup, and what the players it gave up scored
    # in the lineups of the teams that got them.
    got_started: float
    gave_started: float
    # What the players it got scored afterwards wherever they played, and what the players
    # it gave up or released scored.
    got_since: float
    gave_since: float

    @property
    def margin(self) -> float:
        """Its lineup points from the trade, less what the other side got from its players."""
        return _total([self.got_started, -self.gave_started])

    @property
    def since_margin(self) -> float:
        return _total([self.got_since, -self.gave_since])


def ledger(trade: Trade, roster: int) -> Ledger:
    got, gave = trade.got(roster), trade.gave(roster)
    return Ledger(
        got_started=_total(player.started for player in got),
        gave_started=_total(player.started for player in gave),
        got_since=_since(got),
        gave_since=_since((*gave, *trade.let_go(roster))),
    )


@dataclass(frozen=True)
class TradesSummary:
    """One roster's trades in a season, added up."""

    # The trades, and how many of them have a finished week to be graded on.
    trades: int
    graded: int
    got_started: float
    gave_started: float
    got_since: float
    gave_since: float
    # How many graded trades it came out ahead in, behind in and level in, by lineup points.
    ahead: int
    behind: int
    level: int

    @property
    def margin(self) -> float:
        return _total([self.got_started, -self.gave_started])


def summarize(trades: Sequence[Trade], roster: int) -> TradesSummary:
    graded = [ledger(trade, roster) for trade in trades if trade.weeks]
    return TradesSummary(
        trades=len(trades),
        graded=len(graded),
        got_started=_total(side.got_started for side in graded),
        gave_started=_total(side.gave_started for side in graded),
        got_since=_total(side.got_since for side in graded),
        gave_since=_total(side.gave_since for side in graded),
        ahead=sum(side.margin > 0 for side in graded),
        behind=sum(side.margin < 0 for side in graded),
        level=sum(side.margin == 0 for side in graded),
    )
