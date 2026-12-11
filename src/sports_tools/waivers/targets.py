"""Ranked waiver targets for one team, each paired with the player to drop.

A pickup is worth the expected points it adds to the team's best lineup, summed over this
week and the weeks left in the season. That one figure carries what a pickup is judged by:

- Next week and the rest of the season are both in the sum.
- A free agent at the team's weakest position adds the most, because he takes a slot from
  the weakest starter. One who would only sit on the bench adds nothing.
- A week when a starter is on a bye is a week the free agent can fill, and a week when the
  free agent is on a bye is a week he adds nothing.

Each lineup is chosen by the start/sit engine, under its rules: a player whose game has
started is locked, and one ruled out by injury is not started.

The drop for a target is the player whose loss costs the lineup least once the target is
on the team. Among players who cost nothing, it is the one projected for the fewest points.
A player the tool cannot judge is never the drop: one with no projection, one ruled out by
injury, or one whose game has started.

A target is listed only when he clearly beats the bench: the move has to add points, and
the probability that it does has to be outside the coin-flip range the start/sit calls use.
"No move" is a normal result.

Sleeper's trending adds are not points, so they are not mixed into the ranking. They
settle a tie, they are given as a reason, and the most-added free agents the projections
do not rate are listed separately, because the baseline is slow to notice a change in a
player's role and a wave of adds is often the first sign of one.
"""

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from sports_tools.lineup.advice import (
    THIN_HISTORY,
    Candidate,
    Status,
    best_starters,
    classify,
    is_ruled_out,
)
from sports_tools.lineup.confidence import chance_to_outscore, is_coin_flip
from sports_tools.projections.models import Schedule
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup

# The last week of the fantasy season in most leagues. Later weeks are not counted.
FINAL_WEEK = 17

# The most targets listed for a team.
MAX_TARGETS = 5

# The most trending free agents listed beside the targets.
MAX_WATCHED = 5

# The window Sleeper's trending adds are counted over, in hours.
TRENDING_HOURS = 24

# Injury statuses that rule a player out this week and say nothing about the weeks after.
SHORT_TERM = frozenset({"out", "doubtful"})

# A bid is the share of the budget left that matches the pickup's share of the lineup's
# expected points, times this. A pickup that adds 4% to the lineup is worth 20% of it.
BID_FACTOR = 5.0

# The largest share of the budget left that is suggested for one player.
MAX_BID_SHARE = 0.5

# Differences smaller than this come from the order numbers were added in.
_EPSILON = 1e-9


@dataclass(frozen=True)
class WeekOutlooks:
    """Every relevant player's outlook for one week: the team's players and the free agents."""

    week: int
    outlooks: Mapping[str, PlayerOutlook]


@dataclass(frozen=True)
class WeekGain:
    """What a move does to the team's best lineup in one week."""

    week: int
    # The expected points the move adds. Negative when the drop would have started.
    gain: float
    # The slot the target starts in. None when he does not start.
    slot: str | None
    # The target's projected points that week. None when he does not start.
    points: float | None
    # The player who leaves the lineup to make room for him.
    leaver: PlayerOutlook | None
    # The variance of `gain`: the squared spreads of the players who enter or leave.
    variance: float


@dataclass(frozen=True)
class Target:
    """A free agent to pick up, and who to drop for him."""

    player: PlayerOutlook
    # None when the team has an open roster spot.
    drop: PlayerOutlook | None
    # The expected points the move adds to the best lineup over the weeks looked at.
    gain: float
    # The probability that the move adds points.
    chance: float
    weeks: tuple[WeekGain, ...]
    # How many times Sleeper's users added him in the trending window, if he is trending.
    adds: int | None
    # A suggested bid in the league's waiver budget. None when the league has no budget.
    bid: int | None
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Watched:
    """A free agent many Sleeper users are adding, whom the projections do not rate."""

    player: PlayerOutlook
    adds: int
    why: str


# What a team without players is told. Sleeper empties the roster of a team that is out of
# a league that drops one each week, and such a team can claim nobody.
NO_PLAYERS = (
    "This team has no players, so no pickup is suggested. In a league that drops a team "
    "each week, a team without players is out of it."
)


@dataclass(frozen=True)
class WaiverAdvice:
    # The weeks the values cover, the current one first.
    weeks: tuple[int, ...]
    # The best first. Empty when there is no move worth making.
    targets: tuple[Target, ...]
    watched: tuple[Watched, ...]
    # How many players the team can add without a drop.
    open_spots: int
    # What is left of the waiver budget. None when the league has no budget.
    budget_left: int | None
    # How many free agents were looked at.
    pool: int
    # Why no targets were looked for. None when they were.
    note: str | None = None


def has_players(lineup: TeamLineup) -> bool:
    """Whether a team has anyone at all: a starter, or a player on any of its lists."""
    return bool(
        any(item.player for item in lineup.starters)
        or lineup.bench
        or lineup.reserve
        or lineup.taxi
    )


def without_players(weeks: Iterable[int]) -> WaiverAdvice:
    """What a team with no players gets: no targets, and the reason."""
    return WaiverAdvice(
        tuple(weeks), (), (), open_spots=0, budget_left=None, pool=0, note=NO_PLAYERS
    )


def horizon(schedule: Schedule, season: int, week: int) -> tuple[int, ...]:
    """The weeks a pickup is valued over: from `week` to the end of the fantasy season.

    Weeks without games in the schedule are left out. The first week is always kept.
    """
    weeks = range(week, max(week, FINAL_WEEK) + 1)
    return tuple(w for w in weeks if w == week or schedule.has_games(season, w))


def suggested_bid(gain: float, lineup_points: float, budget_left: int) -> int:
    """A bid for a pickup that adds `gain` points to a lineup worth `lineup_points`.

    A rule of thumb from the size of the gain. It knows nothing about how the league bids.
    """
    if budget_left <= 0:
        return 0
    share = MAX_BID_SHARE
    if lineup_points > 0:
        share = min(MAX_BID_SHARE, BID_FACTOR * gain / lineup_points)
    return max(1, math.floor(budget_left * share + 0.5))


def find_targets(  # noqa: PLR0913 - the optional arguments are named
    lineup: TeamLineup,
    free_agents: Iterable[str],
    weeks: Sequence[WeekOutlooks],
    now: datetime,
    *,
    open_spots: int = 0,
    trending: Mapping[str, int] | None = None,
    budget_left: int | None = None,
) -> WaiverAdvice:
    """The free agents worth picking up for a team, best first, with a drop for each.

    `weeks` holds the outlooks for the week being looked at and then each later week to
    count, for the team's players and the free agents alike. `trending` gives Sleeper's
    add counts by player id. `now` must carry a time zone.
    """
    if not weeks:
        raise ValueError("at least one week is needed")
    if not has_players(lineup):
        return without_players(week.week for week in weeks)
    pool = list(free_agents)
    roster = _Roster(lineup, weeks, now)
    trending = trending or {}
    targets = roster.targets(pool, open_spots, trending, budget_left)
    return WaiverAdvice(
        weeks=tuple(week.week for week in weeks),
        targets=targets,
        watched=roster.watched(pool, trending, {target.player.player_id for target in targets}),
        open_spots=open_spots,
        budget_left=budget_left,
        pool=len(pool),
    )


def _total(starters: Iterable[Candidate | None]) -> float:
    return sum(candidate.expected for candidate in starters if candidate is not None)


def _clean(amount: float) -> float:
    return 0.0 if abs(amount) < _EPSILON else amount


def _gain(weeks: Iterable[WeekGain]) -> float:
    return _clean(sum(week.gain for week in weeks))


def _healed(outlooks: Mapping[str, PlayerOutlook]) -> dict[str, PlayerOutlook]:
    """Outlooks for a later week, without the injury statuses that only cover this week."""
    return {
        player_id: replace(outlook, injury_status=None)
        if (outlook.injury_status or "").casefold() in SHORT_TERM
        else outlook
        for player_id, outlook in outlooks.items()
    }


@dataclass(frozen=True)
class _Move:
    add: str
    drop: str | None


def _swapped(lineup: TeamLineup, move: _Move) -> TeamLineup:
    """The team with a free agent on its bench, and without the player dropped for him."""
    starters = tuple(
        LineupSlot(item.slot, None) if item.player and item.player.player_id == move.drop else item
        for item in lineup.starters
    )
    bench = [player for player in lineup.bench if player.player_id != move.drop]
    # The name is a placeholder: the player is described by his outlook.
    return replace(lineup, starters=starters, bench=(*bench, LineupPlayer(move.add, move.add)))


def _week_gain(
    week: int,
    slots: Sequence[LineupSlot],
    before: Sequence[Candidate | None],
    after: Sequence[Candidate | None],
    move: _Move,
) -> WeekGain:
    """What a move does in one week, from the best lineup before it and after it."""
    was = {candidate.player_id: candidate for candidate in before if candidate}
    now = {candidate.player_id: candidate for candidate in after if candidate}
    changed = [
        candidate
        for player_id, candidate in (was | now).items()
        if (player_id in was) != (player_id in now)
    ]
    starting = [
        index
        for index, candidate in enumerate(after)
        if candidate and candidate.player_id == move.add
    ]
    index = starting[0] if starting else None
    leaver = None
    if index is not None:
        leavers = [candidate for player_id, candidate in was.items() if player_id not in now]
        # The dropped player first, then whoever was worth least.
        leavers.sort(key=lambda candidate: (candidate.player_id != move.drop, candidate.expected))
        leaver = leavers[0].outlook if leavers else None
    return WeekGain(
        week=week,
        gain=_clean(_total(after) - _total(before)),
        slot=slots[index].slot if index is not None else None,
        points=now[move.add].expected if index is not None else None,
        leaver=leaver,
        variance=sum((candidate.outlook.spread or 0.0) ** 2 for candidate in changed),
    )


class _Roster:
    """One team over the weeks looked at, and what each possible move does to its lineups."""

    def __init__(self, lineup: TeamLineup, weeks: Sequence[WeekOutlooks], now: datetime) -> None:
        self.lineup = lineup
        self.now = now
        first, *later = weeks
        self.weeks = (first, *(WeekOutlooks(week.week, _healed(week.outlooks)) for week in later))
        # The best lineup each week with the roster as it is.
        self.base = [best_starters(lineup, week.outlooks, now) for week in self.weeks]
        self.points = sum(_total(starters) for starters in self.base)

    def swap(self, add: str, drop: str | None) -> tuple[WeekGain, ...]:
        """What picking up `add`, and dropping `drop` for him, does to each week's lineup."""
        move = _Move(add, drop)
        lineup = _swapped(self.lineup, move)
        return tuple(
            _week_gain(
                week.week,
                lineup.starters,
                before,
                best_starters(lineup, week.outlooks, self.now),
                move,
            )
            for week, before in zip(self.weeks, self.base, strict=True)
        )

    def _outlook(self, player_id: str) -> PlayerOutlook | None:
        return self.weeks[0].outlooks.get(player_id)

    def _rated(self, player_id: str) -> PlayerOutlook:
        """A player's outlook for the first week he is projected, which says what it rests on.

        His outlook for a week he is on a bye has no projection and no games behind it.
        """
        outlooks = [week.outlooks[player_id] for week in self.weeks if player_id in week.outlooks]
        return next((outlook for outlook in outlooks if outlook.points is not None), outlooks[0])

    def _points(self, player_id: str) -> tuple[float, ...]:
        """The points a player is expected to score each week, if he can be started."""
        points = []
        for week in self.weeks:
            outlook = week.outlooks.get(player_id)
            startable = outlook is not None and classify(outlook, self.now) is Status.AVAILABLE
            points.append((outlook.points or 0.0) if outlook and startable else 0.0)
        return tuple(points)

    def _projected(self, player_id: str) -> bool:
        """Whether a player has a projection in any of the weeks."""
        outlooks = (week.outlooks.get(player_id) for week in self.weeks)
        return any(outlook is not None and outlook.points is not None for outlook in outlooks)

    def _shortlist(self, pool: Iterable[str]) -> list[str]:
        """The free agents who could be among the best targets.

        A free agent is left out when enough others at his position are projected for at
        least as many points in every week, because each of them adds at least as much to
        any lineup. Players ruled out by injury are left out: when they return is unknown.
        """
        by_position: dict[str | None, list[tuple[tuple[float, ...], str]]] = defaultdict(list)
        for player_id in pool:
            outlook = self._outlook(player_id)
            if outlook is None or is_ruled_out(outlook):
                continue
            points = self._points(player_id)
            if any(points):
                by_position[outlook.position].append((points, player_id))
        shortlist = []
        for group in by_position.values():
            group.sort(key=lambda item: (-sum(item[0]), item[1]))
            kept: list[tuple[float, ...]] = []
            for points, player_id in group:
                better = sum(
                    all(theirs >= his for theirs, his in zip(other, points, strict=True))
                    for other in kept
                )
                if better < MAX_TARGETS:
                    kept.append(points)
                    shortlist.append(player_id)
        return shortlist

    def _droppable(self) -> list[Candidate]:
        """The players who may be dropped, the one projected for the fewest points first."""
        members = [item.player for item in self.lineup.starters if item.player is not None]
        members += self.lineup.bench
        valued = []
        for member in members:
            outlook = self._outlook(member.player_id)
            if outlook is None or not self._projected(member.player_id):
                continue
            status = classify(outlook, self.now)
            if status in (Status.AVAILABLE, Status.BYE):
                valued.append((sum(self._points(member.player_id)), Candidate(outlook, status)))
        valued.sort(key=lambda item: (item[0], item[1].name, item[1].player_id))
        return [candidate for _, candidate in valued]

    def targets(
        self, pool: Iterable[str], open_spots: int, trending: Mapping[str, int], budget: int | None
    ) -> tuple[Target, ...]:
        # What each free agent adds if nobody has to be dropped: the most he can add.
        alone = [(self.swap(player_id, None), player_id) for player_id in self._shortlist(pool)]
        promising = sorted(
            ((_gain(weeks), player_id, weeks) for weeks, player_id in alone if _gain(weeks) > 0),
            key=lambda item: (-item[0], item[1]),
        )
        droppable = None if open_spots > 0 else self._droppable()
        found: list[Target] = []
        for ceiling, player_id, weeks in promising:
            if len(found) == MAX_TARGETS and ceiling <= found[-1].gain:
                break  # nobody further down the list can add more than the targets found
            target = self._target(player_id, weeks, droppable, trending, budget)
            if target is not None:
                found.append(target)
                found.sort(key=lambda item: (-item.gain, -(item.adds or 0), item.player.name))
                del found[MAX_TARGETS:]
        return tuple(found)

    def _best_drop(
        self, player_id: str, ceiling: float, droppable: Sequence[Candidate]
    ) -> tuple[Candidate, tuple[WeekGain, ...]] | None:
        """The player to drop for a target, and what the move then does each week."""
        best: tuple[Candidate, tuple[WeekGain, ...]] | None = None
        for candidate in droppable:
            weeks = self.swap(player_id, candidate.player_id)
            if best is None or _gain(weeks) > _gain(best[1]):
                best = (candidate, weeks)
            if _gain(weeks) >= ceiling:
                break  # dropping him costs nothing, and the rest are projected for more
        return best

    def _target(
        self,
        player_id: str,
        alone: tuple[WeekGain, ...],
        droppable: Sequence[Candidate] | None,
        trending: Mapping[str, int],
        budget: int | None,
    ) -> Target | None:
        outlook = self.weeks[0].outlooks[player_id]
        drop, weeks = None, alone
        if droppable is not None:
            choice = self._best_drop(player_id, _gain(alone), droppable)
            if choice is None:
                return None  # nobody on the team can be dropped for him
            drop, weeks = choice
        gain = _gain(weeks)
        spread = math.sqrt(sum(week.variance for week in weeks))
        chance = chance_to_outscore(gain, spread, 0.0, 0.0)
        if gain <= 0 or is_coin_flip(chance):
            return None
        adds = trending.get(player_id)
        reasons = _reasons(self._rated(player_id), drop, weeks, _gain(alone) - gain)
        if classify(outlook, self.now) is Status.STARTED:
            reasons.append("His game this week has started, so he adds nothing until next week.")
        if adds is not None:
            reasons.append(
                f"Trending on Sleeper: added {adds:,} times in the last {TRENDING_HOURS} hours."
            )
        return Target(
            player=outlook,
            drop=drop.outlook if drop else None,
            gain=gain,
            chance=chance,
            weeks=weeks,
            adds=adds,
            bid=None if budget is None else suggested_bid(gain, self.points, budget),
            reasons=tuple(reasons),
        )

    def watched(
        self, pool: Iterable[str], trending: Mapping[str, int], targets: set[str]
    ) -> tuple[Watched, ...]:
        """The most-added free agents who are not among the targets, and why not."""
        free = set(pool) - targets
        ranked = sorted(trending.items(), key=lambda item: (-item[1], item[0]))
        watched = []
        for player_id, adds in ranked:
            outlook = self._outlook(player_id)
            if player_id not in free or outlook is None:
                continue
            if is_ruled_out(outlook):
                why = f"He is listed {outlook.injury_status}."
            elif not self._projected(player_id):
                why = "He has no projection."
            else:
                why = "The projections do not rate him among the best pickups for your team."
            watched.append(Watched(outlook, adds, why))
        return tuple(watched[:MAX_WATCHED])


def _week_reason(week: WeekGain, drop: Candidate | None) -> str | None:
    if week.gain == 0:
        return None
    if week.slot is None:
        # Only a drop who would have started can cost points in a week the target sits.
        name = drop.name if drop else "the player dropped"
        return f"Week {week.week}: your lineup loses {-week.gain:.1f} points without {name}."
    start = f"Week {week.week}: starts at {week.slot} for a projected {week.points:.1f} points"
    if week.leaver is None:
        return f"{start}, in a slot that would be empty ({week.gain:+.1f})."
    if drop is not None and week.leaver.player_id == drop.player_id:
        return f"{start}, in place of {week.leaver.name} ({week.gain:+.1f})."
    return f"{start}, and {week.leaver.name} leaves your lineup ({week.gain:+.1f})."


def _reasons(
    outlook: PlayerOutlook, drop: Candidate | None, weeks: Sequence[WeekGain], drop_cost: float
) -> list[str]:
    reasons = [reason for week in weeks if (reason := _week_reason(week, drop)) is not None]
    if drop is None:
        reasons.append("You have an open roster spot, so nobody has to be dropped.")
    elif _clean(drop_cost) > 0:
        reasons.append(
            f"Dropping {drop.name} costs your lineup {drop_cost:.1f} points over these weeks, "
            "which the total already counts. Nobody costs less."
        )
    else:
        reasons.append(f"Dropping {drop.name} costs your lineup nothing in these weeks.")
    if outlook.injury_status:
        reasons.append(
            f"Listed {outlook.injury_status}: check that he is expected to play before you "
            "pick him up."
        )
    if outlook.games < THIN_HISTORY:
        games = outlook.games
        reasons.append(
            f"His projection rests on only {games} past game{'' if games == 1 else 's'}."
        )
    return reasons
