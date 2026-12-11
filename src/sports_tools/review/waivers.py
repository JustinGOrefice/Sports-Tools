"""The owner's waiver claims and free-agent moves, graded on what the players did next.

A pickup is graded three ways, and all three are results:

- What he gave the lineup. His points in the owner's lineup in the weeks after the move,
  as Sleeper recorded them. Points on the bench, or after he was dropped or traded, gave
  the team nothing.
- What he scored since, wherever he played, beside what the player dropped for him scored.
  That is what the move was worth if both had been started every week.
- Who else was there. With the results in hand, which free agents of the same position
  were on nobody's roster that week, and did any go on to score more?

A claim that failed is listed with its bid, the bid that won where another claim did,
and what the player scored since: what was missed. None of this is the decision as it
stood on the day. An injury after a pickup counts as much as a bad choice does, and the
tool's own waiver call for a past week is not replayed.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.review.draft import Outcome


def _total(points: Iterable[float]) -> float:
    """A sum of scores, rounded to the two decimal places a score is given to."""
    return round(sum(points), 2)


@dataclass(frozen=True)
class Pickup:
    """A player the owner's team added, and what he did for it."""

    player_id: str
    name: str
    position: str | None
    # What he scored in the weeks graded, wherever he played. None when the statistics do
    # not follow his position.
    since: Outcome | None
    # His points in the owner's lineup and on the active roster in the weeks graded, and
    # how many of those weeks he started and was on it. Sleeper's list of a week's roster
    # leaves out the reserve and taxi lists, so a week on IR is not counted.
    started: float = 0.0
    rostered: float = 0.0
    weeks_started: int = 0
    weeks_rostered: int = 0
    # How many free agents of his position that week went on to score more than he did,
    # and the one who scored the most. None for both when nobody did, and when the free
    # agents of that week are not known.
    outscored_by: int | None = None
    best_available: Outcome | None = None

    @property
    def unbeaten(self) -> bool:
        """Whether no free agent of his position went on to outscore him."""
        return self.outscored_by == 0


@dataclass(frozen=True)
class Dropped:
    """A player the owner's team let go, and what he scored afterwards."""

    player_id: str
    name: str
    position: str | None
    # None as for `Pickup.since`.
    since: Outcome | None


@dataclass(frozen=True)
class Move:
    """One waiver claim or free-agent move, complete or failed."""

    transaction_id: str
    # Sleeper's type: "waiver" or "free_agent".
    kind: str
    # The week Sleeper lists it under, and when it went through or failed.
    week: int | None
    made: datetime | None
    # The finished weeks it is graded on: those that kicked off after it.
    weeks: tuple[int, ...]
    adds: tuple[Pickup, ...] = ()
    drops: tuple[Dropped, ...] = ()
    # The bid, in a league with a waiver budget.
    bid: int | None = None
    # Whether the claim did not go through, and what Sleeper says about that.
    failed: bool = False
    notes: str | None = None
    # The bid that took the player when this claim failed, and whose it was. None when no
    # other claim that week took him, or the league has no waiver budget.
    winning_bid: int | None = None
    winner: int | None = None
    # The last week the owner's team was in, when the league then put it out. The weeks
    # after it are not graded.
    out_after: int | None = None

    @property
    def is_claim(self) -> bool:
        return self.kind == "waiver"


@dataclass(frozen=True)
class WaiversSummary:
    """One team's moves in a season, added up."""

    # The moves that went through, how many players they added and dropped, and how many
    # of them have a finished week to be graded on.
    moves: int
    adds: int
    drops: int
    graded: int
    # The claims that did not go through.
    failed: int
    # The waiver budget the moves that went through cost.
    spent: int
    # What the pickups scored in the lineup, and what the pickups and the drops scored
    # wherever they played.
    started: float
    adds_since: float
    drops_since: float
    # How many pickups could be set against the free agents of their week, and how many
    # of those no free agent of the same position went on to outscore.
    compared: int
    unbeaten: int

    @property
    def since_margin(self) -> float:
        return _total([self.adds_since, -self.drops_since])


def summarize(moves: Sequence[Move]) -> WaiversSummary:
    done = [move for move in moves if not move.failed]
    graded = [move for move in done if move.weeks]
    adds = [pickup for move in graded for pickup in move.adds]
    drops = [dropped for move in graded for dropped in move.drops]
    compared = [pickup for pickup in adds if pickup.outscored_by is not None]
    return WaiversSummary(
        moves=len(done),
        adds=sum(len(move.adds) for move in done),
        drops=sum(len(move.drops) for move in done),
        graded=len(graded),
        failed=sum(move.failed for move in moves),
        spent=sum(move.bid or 0 for move in done),
        started=_total(pickup.started for pickup in adds),
        adds_since=_total(pickup.since.points for pickup in adds if pickup.since),
        drops_since=_total(dropped.since.points for dropped in drops if dropped.since),
        compared=len(compared),
        unbeaten=sum(pickup.unbeaten for pickup in compared),
    )
