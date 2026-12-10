"""The interface every projection source meets, so a source can be swapped.

A source projects each player's stat line for a week, in Sleeper's stat names (`pass_yd`,
`rec`, `rush_td`). Points are worked out afterwards under each league's own scoring, because
the same stat line is worth different points in different leagues.

There is no spread for each statistic. Statistics move together (a receiver's catches, yards
and touchdowns rise and fall as one), so a spread in points cannot be built from them without
knowing how. Instead the spread is measured in points, under each league's scoring, from how
far a source's past projections missed: see `spread.py`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class StatProjection:
    """A player's expected stat line for one game, if he plays."""

    player_id: str
    position: str
    # The expected amount of each statistic, by Sleeper stat name.
    stats: Mapping[str, float]
    # How many past games the projection rests on.
    games: int
    opponent: str | None = None
    # The multiplier applied for the points the betting lines expect from the team.
    matchup: float = 1.0
    notes: tuple[str, ...] = field(default=())


@dataclass(frozen=True)
class PointsProjection:
    """A player's expected fantasy points under one league's scoring, if he plays."""

    player_id: str
    mean: float
    # One standard deviation around `mean`: the typical miss of past projections like it.
    sd: float


class ProjectionSource(Protocol):
    """Anything that projects players' stat lines for a week."""

    def project_week(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> Mapping[str, StatProjection]:
        """Projections by Sleeper player id, for the players with a game that week.

        `teams` gives each player's current team, which decides his game; a player mapped
        to None is a free agent and gets no projection. A player left out of `teams` is
        taken to be on the team he last played for.
        """
        ...
