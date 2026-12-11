"""A draft, graded pick by pick on what the players went on to score.

Each pick is set against two things, and both are results:

- The going rate. The players of the same position picked nearest to it, before and
  after, say what the league got for that position at that point in the draft. A pick
  that scored more than they did on average beat the going rate.
- What was still on the board. With the results in hand, which players of the same
  position could still have been picked, and did any go on to score more?

Neither is the decision as it stood on draft day. An injury counts against a pick as much
as a bad choice does, and nobody knew either then. The tool gave no advice on the draft,
so there is no pick of its own to compare, as there is for a lineup.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

# How many players of the same position, picked just before a pick and just after it,
# make its going rate.
NEIGHBOURS = 3

# The fewest of them a going rate can be taken from.
MIN_NEIGHBOURS = 2


def _total(points: Iterable[float]) -> float:
    """A sum of scores, rounded to the two decimal places a score is given to."""
    return round(sum(points), 2)


@dataclass(frozen=True)
class Outcome:
    """What a player has scored in the weeks graded, under the league's rules."""

    player_id: str
    name: str
    position: str
    points: float
    # The weeks he has statistics for.
    games: int


@dataclass(frozen=True)
class Pick:
    """One pick of a draft, by any team."""

    # The pick's number in the whole draft, from 1.
    pick_no: int
    round: int
    # The pick within its round, from 1.
    slot: int
    # The team it was made for, by a name that is the same for each of its picks.
    drafter: str
    name: str
    position: str | None
    # None when the statistics do not follow his position, so the pick cannot be graded.
    outcome: Outcome | None
    # Whether he was kept from last season. A keeper was not chosen from the board.
    keeper: bool = False
    # The team the pick belonged to before it was traded, by the name its own picks go
    # under. None when the team that made the pick had it from the start.
    traded_from: str | None = None

    @property
    def graded(self) -> bool:
        return self.outcome is not None and not self.keeper


@dataclass(frozen=True)
class Alternative:
    """A player of the same position who was still on the board when a pick was made."""

    player: Outcome
    # Where he was picked later: the round, and the pick within it. None for both when
    # nobody drafted him.
    round: int | None = None
    slot: int | None = None


@dataclass(frozen=True)
class GradedPick:
    pick: Pick
    # The average scored by the players of his position picked nearest to him. None when
    # too few were, and for a pick that is not graded.
    going_rate: float | None = None
    # How many players of his position still on the board went on to score more than he
    # did, and the one who scored the most.
    outscored_by: int = 0
    best_available: Alternative | None = None

    @property
    def against_rate(self) -> float | None:
        """His points beyond the going rate. Below zero, the pick fell short of it."""
        if self.pick.outcome is None or self.going_rate is None:
            return None
        return _total([self.pick.outcome.points, -self.going_rate])


def _going_rate(peers: Sequence[Pick], index: int) -> float | None:
    """The average of the picks of the same position nearest to the one at `index`."""
    nearest = [*peers[max(0, index - NEIGHBOURS) : index], *peers[index + 1 :][:NEIGHBOURS]]
    points = [peer.outcome.points for peer in nearest if peer.outcome is not None]
    if len(points) < MIN_NEIGHBOURS:
        return None
    return round(sum(points) / len(points), 2)


def grade_draft(picks: Iterable[Pick], undrafted: Iterable[Outcome] = ()) -> list[GradedPick]:
    """Grade every pick of a draft, in the order the picks were made.

    `undrafted` holds the players nobody picked who could have been. Keepers and players
    whose position the statistics do not follow are returned ungraded, and they count
    neither towards a going rate nor as players still on the board.
    """
    ordered = sorted(picks, key=lambda pick: pick.pick_no)
    # The picks made from the board, by position, in the order they were made.
    peers: dict[str, list[Pick]] = defaultdict(list)
    for pick in ordered:
        if pick.outcome is not None and pick.graded:
            peers[pick.outcome.position].append(pick)
    free: dict[str, list[Alternative]] = defaultdict(list)
    for player in undrafted:
        free[player.position].append(Alternative(player))
    graded = []
    for pick in ordered:
        outcome = pick.outcome
        if outcome is None or not pick.graded:
            graded.append(GradedPick(pick))
            continue
        same = peers[outcome.position]
        index = same.index(pick)
        later = [
            Alternative(peer.outcome, peer.round, peer.slot)
            for peer in same[index + 1 :]
            if peer.outcome is not None
        ]
        better = [
            other
            for other in (*later, *free[outcome.position])
            if other.player.points > outcome.points
        ]
        graded.append(
            GradedPick(
                pick=pick,
                going_rate=_going_rate(same, index),
                outscored_by=len(better),
                best_available=max(better, key=lambda other: other.player.points, default=None),
            )
        )
    return graded


@dataclass(frozen=True)
class DraftSummary:
    """One drafter's picks, added up."""

    # Every pick he made, and how many of them have a going rate to be set against.
    picks: int
    rated: int
    # What the rated picks scored, and what their going rates come to.
    points: float
    going_rate: float
    # How many of them scored more than their going rate, and how many fewer.
    ahead: int
    behind: int
    # The picks furthest ahead of their going rate and furthest behind it. None when no
    # pick has one.
    best: GradedPick | None
    worst: GradedPick | None
    # His place among the drafters by points against the going rate, from 1, and how many
    # drafters there are to be placed among. None when he has no rated pick.
    rank: int | None
    drafters: int
    # The picks that could be graded, and how many of those no player of the same position
    # still on the board went on to outscore.
    graded: int
    unbeaten: int

    @property
    def against_rate(self) -> float:
        return _total([self.points, -self.going_rate])


def _margins(picks: Iterable[GradedPick]) -> dict[str, float]:
    """Each drafter's points against the going rate, over the picks that have one."""
    totals: dict[str, float] = defaultdict(float)
    for graded in picks:
        margin = graded.against_rate
        if margin is not None:
            totals[graded.pick.drafter] += margin
    return {drafter: _total([total]) for drafter, total in totals.items()}


def summarize(picks: Sequence[GradedPick], drafter: str) -> DraftSummary:
    """Add one drafter's picks up, and place him among everyone who drafted."""
    mine = [graded for graded in picks if graded.pick.drafter == drafter]
    rated = [graded for graded in mine if graded.against_rate is not None]
    comparable = [graded for graded in mine if graded.pick.graded]
    margins = _margins(picks)
    own = margins.get(drafter)

    def margin(graded: GradedPick) -> float:
        return graded.against_rate or 0.0

    return DraftSummary(
        picks=len(mine),
        rated=len(rated),
        points=_total(graded.pick.outcome.points for graded in rated if graded.pick.outcome),
        going_rate=_total(graded.going_rate or 0.0 for graded in rated),
        ahead=sum(margin(graded) > 0 for graded in rated),
        behind=sum(margin(graded) < 0 for graded in rated),
        best=max(rated, key=margin, default=None),
        worst=min(rated, key=margin, default=None),
        rank=None if own is None else 1 + sum(other > own for other in margins.values()),
        drafters=len(margins),
        graded=len(comparable),
        unbeaten=sum(graded.outscored_by == 0 for graded in comparable),
    )
