"""The chance to win this week's matchup, and when a riskier or a steadier player helps it.

Each starter's score is treated as the start/sit calls treat it: normal around his
projected points, with the projection's spread as the standard deviation, and linked to a
player in the same game, on either team, by `SAME_GAME_LINK`. A team's score is the sum of
its starters' scores, so the gap between the two teams' scores is normal as well, and the
chance to win is the chance that the gap is above zero. Under these assumptions the figure
is exact, so nothing is simulated.

What each starter counts for:

- A starter whose game is over counts at the points Sleeper has for him, with no spread.
- A starter whose game is on counts at his points so far, plus the share of his projection
  for the time left on the clock, with the spread shrunk to match: a game is taken to last
  `GAME_LENGTH`, and to score at an even rate. That is rough, and the report says so.
- A starter on a bye, without an NFL team, or listed as out, doubtful, on injured reserve
  or suspended counts for nothing, as in the start/sit calls.
- A starter without a projection, such as a team defence, counts for nothing, and the
  report says so.
- A questionable starter counts at his full projection, as in the start/sit calls.

The lineup that maximizes expected points does not always give the best chance to win. A
team expected to lose needs a score that can swing high, so a player with a wider spread
can be worth a little less on average; a team expected to win wants the opposite. For
each bench player, starting him in place of the starter the start/sit engine would take
out is checked, and the swaps that raise the chance to win by `MIN_GAIN` or more are
listed.

A playoff round may last two weeks, and then the match goes to the team that scores more
over both. The chance to win is then for the round: the other week's gap is added to this
week's, and so is its variance, as the chance to win the title adds them (`playoffs.py`).
The two weeks are independent of each other. The other week counts at Sleeper's points once
its games are over, as set with the points so far while they are on, and, before anyone has
set a lineup for it, with the lineup the start/sit engine would set for each team.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

from sports_tools.lineup.advice import Advice, Change, is_ruled_out
from sports_tools.lineup.confidence import SAME_GAME_LINK, chance_to_outscore
from sports_tools.projections.outlook import PlayerOutlook

# A swap from the recommended lineup is listed when it raises the chance to win by at least
# this much. Smaller gains are within the roughness of the spreads themselves.
MIN_GAIN = 0.005

# How long after kickoff a game is taken to be on. An NFL game takes a little over three
# hours from kickoff, and one that goes to overtime longer.
GAME_LENGTH = timedelta(hours=3, minutes=30)


class Basis(StrEnum):
    """What a starter counts for."""

    PROJECTED = "projected"
    LIVE = "live"
    SCORED = "scored"
    OUT = "out"
    BYE = "bye"
    NO_TEAM = "no team"
    UNPROJECTED = "unprojected"
    EMPTY = "empty"


@dataclass(frozen=True)
class Entry:
    """One starting slot, and the score it counts for."""

    slot: str
    # None when the slot is empty.
    player: PlayerOutlook | None
    basis: Basis
    # The expected points the slot adds, and one standard deviation around them.
    points: float
    spread: float = 0.0
    # The points Sleeper has for him so far, once his game has kicked off.
    so_far: float = 0.0


@dataclass(frozen=True)
class Side:
    """A team's starters."""

    team_name: str
    entries: tuple[Entry, ...]

    @property
    def points(self) -> float:
        return sum(entry.points for entry in self.entries)

    @property
    def spread(self) -> float:
        """One standard deviation around the team's score."""
        return math.sqrt(max(_variance(self.entries), 0.0))

    def without_scores(self) -> tuple[Entry, ...]:
        """The starters who count for nothing as they stand: empty, out, on a bye or teamless."""
        return tuple(
            entry
            for entry in self.entries
            if entry.basis in (Basis.EMPTY, Basis.OUT, Basis.BYE, Basis.NO_TEAM)
        )

    def unprojected(self) -> tuple[Entry, ...]:
        return tuple(entry for entry in self.entries if entry.basis is Basis.UNPROJECTED)

    def live(self) -> tuple[Entry, ...]:
        """The starters whose games are on now."""
        return tuple(entry for entry in self.entries if entry.basis is Basis.LIVE)


class Counted(StrEnum):
    """How the other week of a playoff round over two weeks counts."""

    # Every game of it is over: Sleeper's points.
    PLAYED = "played"
    # Its games are on or still to come, and the lineups are set: as set, with the points so far.
    SET = "set"
    # It is still to come: the lineup the start/sit engine would set, for each team.
    ADVISED = "advised"


@dataclass(frozen=True)
class OtherWeek:
    """The other week of a playoff round played over two weeks, as the round counts it."""

    # The round's weeks, in order, and which of them this is.
    weeks: tuple[int, ...]
    week: int
    counted: Counted
    mine: Side
    opponent: Side

    @property
    def this_week(self) -> int:
        """The week the lineup is set for: the round's other week."""
        return next(week for week in self.weeks if week != self.week)


@dataclass(frozen=True)
class Swap:
    """A bench player who raises the chance to win, though he is expected to score less."""

    start: PlayerOutlook
    # The starter in the recommended lineup he would replace, and that starter's slot.
    sit: PlayerOutlook
    slot: str
    # The expected points given up, and the chance to win with the swap.
    cost: float
    chance: float


@dataclass(frozen=True)
class MatchupOutlook:
    """The chance to win a week's matchup, with the lineup as set and as recommended."""

    mine: Side
    opponent: Side
    # The chance to win with the lineup as it is set now.
    chance: float
    # The start/sit engine's changes. Empty when it would start the same players.
    changes: tuple[Change, ...] = ()
    # The recommended lineup and its chance to win. None without changes.
    recommended: Side | None = None
    recommended_chance: float | None = None
    # Swaps from the recommended lineup that raise the chance to win, the best first.
    swaps: tuple[Swap, ...] = ()
    # The round's other week, when it lasts two weeks. Every chance above is for the round.
    other: OtherWeek | None = None

    @property
    def best(self) -> Side:
        """The lineup the swaps start from: the recommended one, or the one set."""
        return self.recommended or self.mine

    @property
    def best_chance(self) -> float:
        return self.chance if self.recommended_chance is None else self.recommended_chance


def count(
    slot: str, player: PlayerOutlook | None, now: datetime, scored: Mapping[str, float]
) -> Entry:
    """What a starter counts for. `scored` holds Sleeper's points so far by player id."""
    if player is None:
        return Entry(slot, None, Basis.EMPTY, 0.0)
    kickoff = player.kickoff
    if kickoff is not None and kickoff <= now:
        return _kicked_off(slot, player, now - kickoff, scored.get(player.player_id, 0.0))
    projection = player.projection
    idle = _idle(player)
    if idle is not None or projection is None:
        return Entry(slot, player, idle or Basis.UNPROJECTED, 0.0)
    return Entry(slot, player, Basis.PROJECTED, projection.mean, projection.sd)


def _kicked_off(slot: str, player: PlayerOutlook, elapsed: timedelta, so_far: float) -> Entry:
    """A starter whose game has kicked off: what he has scored, and his share still to come."""
    left = 1.0 - elapsed / GAME_LENGTH
    if left <= 0.0:
        return Entry(slot, player, Basis.SCORED, so_far, so_far=so_far)
    projection = player.projection
    if projection is None or is_ruled_out(player):
        return Entry(slot, player, Basis.LIVE, so_far, so_far=so_far)
    # Scoring at an even rate, the share still to come has that share of the projection and,
    # as a sum of independent parts, that share of its variance.
    points = so_far + left * projection.mean
    return Entry(slot, player, Basis.LIVE, points, math.sqrt(left) * projection.sd, so_far)


def _idle(player: PlayerOutlook) -> Basis | None:
    """Why a starter whose game is still to come will not score. None when he may."""
    if is_ruled_out(player):
        return Basis.OUT
    if player.bye:
        return Basis.BYE
    if player.team is None and player.position is not None:
        return Basis.NO_TEAM
    return None


def side(
    team_name: str,
    starters: Iterable[tuple[str, PlayerOutlook | None]],
    now: datetime,
    scored: Mapping[str, float],
) -> Side:
    """A team's starters, each with what he counts for."""
    return Side(team_name, tuple(count(slot, player, now, scored) for slot, player in starters))


def _covariance(first: Entry, second: Entry, link: float) -> float:
    """How far two starters' scores move together. Each must be a different player."""
    if not first.spread or not second.spread or first.player is None or second.player is None:
        return 0.0
    if not first.player.same_game(second.player):
        return 0.0
    return link * first.spread * second.spread


def _variance(entries: Sequence[Entry], link: float = SAME_GAME_LINK) -> float:
    """The variance of a team's score: each starter's own, and twice each pair's covariance."""
    own = sum(entry.spread * entry.spread for entry in entries)
    pairs = sum(
        _covariance(one, entries[later], link)
        for index, one in enumerate(entries)
        for later in range(index + 1, len(entries))
    )
    return own + 2.0 * pairs


def _between(first: Sequence[Entry], second: Sequence[Entry], link: float) -> float:
    """The covariance of two teams' scores."""
    return sum(_covariance(one, other, link) for one in first for other in second)


def gap(mine: Side, opponent: Side, link: float = SAME_GAME_LINK) -> tuple[float, float]:
    """How much the first team is expected to outscore the second by, and that gap's variance."""
    variance = (
        _variance(mine.entries, link)
        + _variance(opponent.entries, link)
        - 2.0 * _between(mine.entries, opponent.entries, link)
    )
    return mine.points - opponent.points, max(variance, 0.0)


def win_chance(
    mine: Side, opponent: Side, link: float = SAME_GAME_LINK, other: OtherWeek | None = None
) -> float:
    """The probability that the first team outscores the second, over the round with `other`."""
    expected, variance = gap(mine, opponent, link)
    if other is not None:
        # The weeks are independent, so their gaps and their variances add.
        more, spread = gap(other.mine, other.opponent, link)
        expected += more
        variance += spread
    # The gap between the scores is normal: its spread is the square root of its variance.
    return chance_to_outscore(expected, math.sqrt(variance), 0.0, 0.0)


def _swaps(  # noqa: PLR0913, PLR0917 - the matchup as `assess` has it, passed on whole
    advice: Advice,
    best: Side,
    opponent: Side,
    chance: float,
    now: datetime,
    other: OtherWeek | None,
) -> tuple[Swap, ...]:
    """The bench players who raise the chance to win over the recommended lineup."""
    swaps = []
    where = {
        entry.player.player_id: index for index, entry in enumerate(best.entries) if entry.player
    }
    for call in advice.bench:
        sit = call.instead_of
        place = where.get(sit.player_id) if sit else None
        if sit is None or call.slot is None or place is None:
            continue
        old = best.entries[place]
        new = count(old.slot, call.player, now, {})
        # Only two players who are both still to play, with projections, are weighed.
        if new.basis is not Basis.PROJECTED or old.basis is not Basis.PROJECTED:
            continue
        entries = (*best.entries[:place], new, *best.entries[place + 1 :])
        swapped = win_chance(replace(best, entries=entries), opponent, other=other)
        if swapped - chance >= MIN_GAIN - 1e-12:
            swaps.append(Swap(call.player, sit, call.slot, old.points - new.points, swapped))
    swaps.sort(key=lambda swap: -swap.chance)
    return tuple(swaps)


def assess(  # noqa: PLR0913, PLR0917 - the matchup's parts, as the caller has read them
    mine: Side,
    advice: Advice,
    opponent: Side,
    now: datetime,
    scored: Mapping[str, float],
    other: OtherWeek | None = None,
) -> MatchupOutlook:
    """The chance to win with the lineup as set and as recommended, and the swaps that help.

    `mine` is the lineup as set, `advice` the start/sit engine's calls for it and `scored`
    Sleeper's points so far by player id, for both teams. With `other`, the round's other
    week, every chance is for the round.
    """
    chance = win_chance(mine, opponent, other=other)
    recommended = recommended_chance = None
    if advice.changes:
        starters = [(call.slot, call.player) for call in advice.calls]
        recommended = side(mine.team_name, starters, now, scored)
        recommended_chance = win_chance(recommended, opponent, other=other)
    outlook = MatchupOutlook(
        mine, opponent, chance, advice.changes, recommended, recommended_chance, other=other
    )
    swaps = _swaps(advice, outlook.best, opponent, outlook.best_chance, now, other)
    return replace(outlook, swaps=swaps)
